"use client";

import { GeoJSONSource, LngLatBounds, Map as MapLibreMap, NavigationControl, Popup, setWorkerUrl } from "maplibre-gl";
import { useEffect, useId, useMemo, useRef, useState, type RefObject } from "react";
import { publicMapConfig, withCartoBasemapKey } from "../../config/map";
import { riskLevels } from "../../config/risk-levels";
import { toMapLibrePoints, toMapPosition, type RiskColors } from "./maplibre-points";
import { formatRiskIndex, type PublicRiskPoint } from "./public-points";
import type { RiskMapProps } from "./RiskMap";

// Next emite este recurso del paquete junto al bundle; no depende de un CDN de workers.
setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).href);

const POINTS_SOURCE = "alervi-public-points";
const POINTS_LAYER = "alervi-risk-points";
const SELECTION_LAYER = "alervi-point-selection";
const PUBLIC_SCOPE = "Capa pública general, sin filtro temporal.";
const LOADING = { status: "loading" } as const;
const READY = { status: "ready" } as const;

type CartographyState = typeof LOADING | typeof READY | {
  status: "error" | "unsupported";
  message: string;
};
type MapSnapshot = {
  basePoints: readonly PublicRiskPoint[];
  points: readonly PublicRiskPoint[];
  selectedId: number | null;
  selectionRevision: number;
  scopeLabel: string;
  onSelect: RiskMapProps["onSelect"];
};
type MapColors = { risks: RiskColors; surface: string; heading: string };

function readMapColors(container: HTMLElement): MapColors {
  const style = getComputedStyle(container);
  const resolve = (value: string) => style.getPropertyValue(value.slice(4, -1)).trim();
  return {
    risks: {
      CRITICO: resolve(riskLevels.CRITICO.markerColor),
      ALTO: resolve(riskLevels.ALTO.markerColor),
      MEDIO: resolve(riskLevels.MEDIO.markerColor),
      BAJO: resolve(riskLevels.BAJO.markerColor),
    },
    surface: style.getPropertyValue("--color-surface").trim(),
    heading: style.getPropertyValue("--color-heading").trim(),
  };
}

function addRiskLayers(map: MapLibreMap, snapshot: MapSnapshot, colors: MapColors) {
  map.addSource(POINTS_SOURCE, { type: "geojson", data: toMapLibrePoints(snapshot.points, colors.risks) });
  map.addLayer({
    id: SELECTION_LAYER,
    type: "circle",
    source: POINTS_SOURCE,
    filter: ["==", ["get", "id_punto"], snapshot.selectedId ?? -1],
    paint: {
      "circle-radius": 15,
      "circle-opacity": 0,
      "circle-stroke-width": 2,
      "circle-stroke-color": colors.heading,
    },
  });
  map.addLayer({
    id: POINTS_LAYER,
    type: "circle",
    source: POINTS_SOURCE,
    paint: {
      "circle-radius": 8,
      "circle-color": ["get", "marker_color"],
      "circle-stroke-width": 2,
      "circle-stroke-color": colors.surface,
    },
  });
}

function fitAllPoints(map: MapLibreMap, points: readonly PublicRiskPoint[]) {
  if (!points.length) return;
  const bounds = new LngLatBounds();
  for (const point of points) bounds.extend(toMapPosition(point.position));
  map.fitBounds(bounds, { padding: 32, maxZoom: 16, duration: 0 });
}

function pointPopup(point: PublicRiskPoint, scopeLabel: string, onClose: () => void): HTMLElement {
  const content = document.createElement("div");
  content.className = "public-point-popup";
  // Destino del foco cuando el punto se elige desde una lista; Esc lo cierra.
  content.setAttribute("role", "group");
  content.setAttribute("aria-label", `Información de ${point.nombre_interseccion}`);
  content.tabIndex = -1;
  const header = document.createElement("div");
  header.className = "public-point-popup__header";
  const title = document.createElement("h3");
  title.textContent = point.nombre_interseccion;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "icon-button";
  close.setAttribute("aria-label", "Cerrar información del punto");
  const closeSymbol = document.createElement("span");
  closeSymbol.textContent = "×";
  closeSymbol.setAttribute("aria-hidden", "true");
  close.append(closeSymbol);
  close.addEventListener("click", onClose);
  header.append(title, close);

  const priority = document.createElement("div");
  priority.className = "public-point-popup__priority";
  const level = document.createElement("span");
  level.className = "risk-badge";
  level.textContent = riskLevels[point.nivel_riesgo].label;
  level.style.color = riskLevels[point.nivel_riesgo].color;
  level.style.backgroundColor = riskLevels[point.nivel_riesgo].background;
  const index = document.createElement("span");
  index.textContent = `IP ${formatRiskIndex(point.indice_prioridad)}/100`;
  priority.append(level, index);
  const counts = document.createElement("p");
  counts.textContent = `${point.total_siniestros} siniestros registrados · ${point.comuna}`;
  content.append(header, priority, counts);
  if (point.resumen_publico) {
    const summary = document.createElement("p");
    summary.textContent = point.resumen_publico;
    content.append(summary);
  }
  const scope = document.createElement("p");
  scope.className = "text-muted";
  scope.textContent = scopeLabel;
  content.append(scope);
  return content;
}

function dismissPopup(map: MapLibreMap, popup: Popup, { selectedId, onSelect }: MapSnapshot) {
  if (selectedId === null || !popup.isOpen()) return;
  popup.remove();
  onSelect(selectedId);
  // El foco queda en el mapa para seguir moviéndolo con las flechas.
  map.getCanvas().focus({ preventScroll: true });
}

const PAN_STEP = 100;
const PAN_KEYS: Record<string, [number, number]> = {
  ArrowUp: [0, -PAN_STEP],
  ArrowDown: [0, PAN_STEP],
  ArrowLeft: [-PAN_STEP, 0],
  ArrowRight: [PAN_STEP, 0],
};

/** Desde la información del punto, flechas y +/- siguen controlando el mapa. */
function handlePopupNavigation(map: MapLibreMap, key: string): boolean {
  const pan = PAN_KEYS[key];
  if (pan) {
    map.panBy(pan, { duration: 0 });
    return true;
  }
  if (key === "+" || key === "=") {
    map.zoomIn({ duration: 0 });
    return true;
  }
  if (key === "-" || key === "_") {
    map.zoomOut({ duration: 0 });
    return true;
  }
  return false;
}

type MapRefs = {
  map: RefObject<MapLibreMap | null>;
  popup: RefObject<Popup | null>;
  snapshot: RefObject<MapSnapshot>;
};

function dismissSelection(refs: MapRefs) {
  const map = refs.map.current;
  const popup = refs.popup.current;
  if (!map || !popup) return;
  dismissPopup(map, popup, refs.snapshot.current);
}

function updateSelection(map: MapLibreMap, popup: Popup, snapshot: MapSnapshot, onDismiss: () => void) {
  if (!map.getLayer(SELECTION_LAYER)) return;
  map.setFilter(SELECTION_LAYER, ["==", ["get", "id_punto"], snapshot.selectedId ?? -1]);
  const selected = snapshot.points.find((point) => point.id_punto === snapshot.selectedId);
  popup.remove();
  if (!selected) return;
  const position = toMapPosition(selected.position);
  // Movimientos sin animación, también con prefers-reduced-motion.
  map.easeTo({
    center: position,
    zoom: Math.max(map.getZoom(), 16),
    offset: [0, Math.min(96, map.getContainer().clientHeight / 4)],
    duration: 0,
  });
  popup.setLngLat(position)
    .setDOMContent(pointPopup(selected, snapshot.scopeLabel, onDismiss))
    .addTo(map);
}

function cartographyError(error: unknown): string {
  const status = typeof error === "object" && error !== null && "status" in error ? error.status : null;
  if (status === 401 || status === 403) {
    return `CARTO rechazó el acceso al mapa base (HTTP ${status}). Revisa la clave pública y sus restricciones de acceso. La lista de puntos sigue disponible.`;
  }
  return "No se pudo cargar el estilo o parte de los recursos de CARTO. Revisa la conexión e intenta nuevamente. La lista de puntos sigue disponible.";
}

export default function RiskMapClient({ points, selectedId, selectionRevision = 0, onSelect, focusPoint, zoomOutOnDeselect = false, ariaLabel = "Mapa público de puntos críticos de Concepción" }: RiskMapProps) {
  const keyboardHelpId = useId();
  const displayedPoints = useMemo(() => {
    if (!focusPoint) return points;
    const existing = points.find((point) => point.id_punto === focusPoint.point.id_punto);
    if (existing === focusPoint.point) return points;
    return existing
      ? points.map((point) => point.id_punto === focusPoint.point.id_punto ? focusPoint.point : point)
      : [...points, focusPoint.point];
  }, [points, focusPoint]);
  const scopeLabel = focusPoint?.point.id_punto === selectedId ? focusPoint.scopeLabel : PUBLIC_SCOPE;
  const snapshotRef = useRef<MapSnapshot>({ basePoints: points, points: displayedPoints, selectedId, selectionRevision, scopeLabel, onSelect });
  const containerRef = useRef<HTMLDivElement>(null);
  const resetButtonRef = useRef<HTMLButtonElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const popupRef = useRef<Popup | null>(null);
  const colorsRef = useRef<MapColors | null>(null);
  const viewportRef = useRef<HTMLDivElement>(null);
  const refs = useMemo<MapRefs>(() => ({ map: mapRef, popup: popupRef, snapshot: snapshotRef }), []);
  const [cartography, setCartography] = useState<CartographyState>(LOADING);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const previous = snapshotRef.current;
    const snapshot = { basePoints: points, points: displayedPoints, selectedId, selectionRevision, scopeLabel, onSelect };
    snapshotRef.current = snapshot;
    const map = mapRef.current;
    const popup = popupRef.current;
    if (!map || !popup || !map.getLayer(POINTS_LAYER)) return;
    const pointsChanged = previous.points !== displayedPoints;
    const layerChanged = previous.basePoints !== points;
    if (pointsChanged && colorsRef.current) {
      const source = map.getSource(POINTS_SOURCE);
      if (source instanceof GeoJSONSource) source.setData(toMapLibrePoints(displayedPoints, colorsRef.current.risks));
    }
    // Cambiar la selección no vuelve a encuadrar toda la capa comunal.
    if (layerChanged) fitAllPoints(map, displayedPoints);
    const selectionChanged = previous.selectedId !== selectedId || previous.selectionRevision !== selectionRevision;
    if (pointsChanged || selectionChanged || previous.scopeLabel !== scopeLabel) {
      const active = document.activeElement;
      updateSelection(map, popup, snapshot, () => dismissSelection(refs));
      // Una selección hecha desde un control fuera del mapa (lista o panel) lleva el foco
      // a la información del punto. La carga inicial y el clic en un marcador no lo mueven.
      const content = popup.isOpen() ? popup.getElement().querySelector<HTMLElement>(".public-point-popup") : null;
      if (selectionChanged && content && active instanceof HTMLElement && active !== document.body && !viewportRef.current?.contains(active)) {
        content.focus({ preventScroll: true });
        viewportRef.current?.scrollIntoView({ block: "nearest" });
      }
    }
    if (zoomOutOnDeselect && previous.selectedId !== null && selectedId === null && !layerChanged) {
      map.easeTo({ zoom: Math.max(map.getMinZoom(), map.getZoom() - 1), duration: 0 });
    }
  }, [points, displayedPoints, selectedId, selectionRevision, scopeLabel, onSelect, zoomOutOnDeselect, refs]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    let active = true;
    let failed = false;
    let map: MapLibreMap | null = null;
    let observer: ResizeObserver | null = null;
    const popup = new Popup({ anchor: "bottom", closeButton: false, closeOnClick: false, focusAfterOpen: false, maxWidth: "min(280px, calc(100% - 24px))", offset: 16 });
    const timeout = window.setTimeout(() => {
      if (active) {
        failed = true;
        setCartography({ status: "error", message: "CARTO tardó demasiado en cargar el mapa base. Puedes reintentar y seguir consultando la lista de puntos." });
      }
    }, 20_000);

    try {
      const colors = readMapColors(container);
      colorsRef.current = colors;
      map = new MapLibreMap({
        container,
        style: publicMapConfig.styleUrl,
        center: publicMapConfig.center,
        zoom: publicMapConfig.zoom,
        minZoom: publicMapConfig.minZoom,
        maxZoom: publicMapConfig.maxZoom,
        maxPitch: 0,
        dragRotate: false,
        touchPitch: false,
        pitchWithRotate: false,
        scrollZoom: false,
        renderWorldCopies: false,
        attributionControl: { compact: false },
        transformRequest: (url) => ({ url: withCartoBasemapKey(url), credentials: "same-origin" }),
        locale: {
          "Map.Title": "Mapa de Concepción",
          "NavigationControl.ZoomIn": "Acercar",
          "NavigationControl.ZoomOut": "Alejar",
          "AttributionControl.ToggleAttribution": "Mostrar atribuciones del mapa",
        },
      });
      const currentMap = map;
      mapRef.current = currentMap;
      popupRef.current = popup;
      currentMap.getCanvas().setAttribute("aria-describedby", keyboardHelpId);
      currentMap.touchZoomRotate.disableRotation();
      currentMap.keyboard.disableRotation();
      currentMap.addControl(new NavigationControl({ showCompass: false }), "top-left");
      currentMap.on("style.load", () => {
        if (!active) return;
        const snapshot = snapshotRef.current;
        addRiskLayers(currentMap, snapshot, colors);
        fitAllPoints(currentMap, snapshot.points);
        updateSelection(currentMap, popup, snapshot, () => dismissSelection(refs));
      });
      currentMap.on("idle", () => {
        if (!active) return;
        window.clearTimeout(timeout);
        if (!failed) setCartography(READY);
      });
      currentMap.on("error", (event) => {
        if (!active) return;
        failed = true;
        window.clearTimeout(timeout);
        setCartography({ status: "error", message: cartographyError(event.error) });
      });
      currentMap.on("webglcontextlost", () => {
        if (!active) return;
        failed = true;
        setCartography({ status: "unsupported", message: "El navegador perdió el contexto gráfico del mapa. Puedes reintentar o consultar los puntos desde la lista." });
      });
      currentMap.on("click", POINTS_LAYER, (event) => {
        const id = event.features?.[0]?.properties?.id_punto;
        const snapshot = snapshotRef.current;
        if (typeof id === "number" && snapshot.points.some((point) => point.id_punto === id)) snapshot.onSelect(id);
      });
      currentMap.on("mouseenter", POINTS_LAYER, () => { currentMap.getCanvas().style.cursor = "pointer"; });
      currentMap.on("mouseleave", POINTS_LAYER, () => { currentMap.getCanvas().style.cursor = ""; });
      let width = container.clientWidth;
      let height = container.clientHeight;
      observer = new ResizeObserver(() => {
        if (width === container.clientWidth && height === container.clientHeight) return;
        width = container.clientWidth;
        height = container.clientHeight;
        currentMap.resize();
        if (snapshotRef.current.selectedId !== null) updateSelection(currentMap, popup, snapshotRef.current, () => dismissSelection(refs));
      });
      observer.observe(container);
    } catch {
      failed = true;
      window.clearTimeout(timeout);
      map?.remove();
      map = null;
      mapRef.current = null;
      popupRef.current = null;
      container.replaceChildren();
      queueMicrotask(() => {
        if (active) setCartography({ status: "unsupported", message: "No se pudo iniciar el mapa. Comprueba que el navegador admita WebGL 2 y tenga aceleración gráfica disponible. La lista y la navegación siguen disponibles." });
      });
    }

    return () => {
      active = false;
      window.clearTimeout(timeout);
      observer?.disconnect();
      popup.remove();
      map?.remove();
      mapRef.current = null;
      popupRef.current = null;
    };
  }, [attempt, keyboardHelpId, refs]);

  function retryMap() {
    resetButtonRef.current?.focus();
    setCartography(LOADING);
    setAttempt((value) => value + 1);
  }

  function resetView() {
    if (!mapRef.current) return;
    popupRef.current?.remove();
    fitAllPoints(mapRef.current, snapshotRef.current.points);
  }

  const mapError = cartography.status === "error" || cartography.status === "unsupported" ? cartography.message : null;

  return (
    <div className="risk-map">
      <div className="risk-map-toolbar">
        <p id={keyboardHelpId}>Elige un marcador o un punto de la lista. Al elegirlo desde la lista, el foco pasa a su información en el mapa. Usa las flechas para mover el mapa, las teclas + y - para acercar o alejar, y Esc para cerrar la información.</p>
        <button ref={resetButtonRef} type="button" className="button-secondary" onClick={resetView}>Ver todos los puntos</button>
      </div>
      <div ref={viewportRef} role="region" aria-label={ariaLabel} className="risk-map-viewport" onKeyDown={(event) => {
        const map = mapRef.current;
        const popup = popupRef.current;
        if (!map || !popup?.isOpen()) return;
        const inPopup = event.target instanceof Node && popup.getElement().contains(event.target);
        if (event.key === "Escape" && (inPopup || event.target === map.getCanvas())) {
          event.preventDefault();
          dismissSelection(refs);
          return;
        }
        if (inPopup && !event.altKey && !event.ctrlKey && !event.metaKey && handlePopupNavigation(map, event.key)) event.preventDefault();
      }}>
        <div ref={containerRef} className="risk-map-canvas" />
      </div>
      <div className={mapError ? "map-cartography-error" : "map-base-status"}>
        <p role="status">{mapError ?? (cartography.status === "loading" ? "Cargando mapa vectorial de CARTO…" : "Mapa base: CARTO Positron vectorial · OpenStreetMap / CARTO")}</p>
        {mapError && <button type="button" className="button-secondary" onClick={retryMap}>Reintentar mapa base</button>}
      </div>
    </div>
  );
}

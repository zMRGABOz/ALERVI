/**
 * Símbolo de ALERVI: una calzada en perspectiva con su demarcación central.
 * Es decorativo; el nombre accesible lo entrega el enlace que lo contiene.
 */
export function BrandMark({ size = 40 }: { size?: number }) {
  return (
    <span className="brand-mark" style={{ width: size, height: size }}>
      <svg aria-hidden="true" focusable="false" viewBox="0 0 40 40" width={size} height={size}>
        <path className="brand-mark__road" d="M15.5 7 8 33h24L24.5 7Z" />
        <path className="brand-mark__edge" d="M15.5 7 8 33M24.5 7 32 33" />
        <path className="brand-mark__lane" d="M20 9v4m0 4.5v5m0 5v5" />
      </svg>
    </span>
  );
}

export function BrandLockup({ description }: { description: string }) {
  return (
    <>
      <BrandMark />
      <span className="municipal-brand__text">
        <span className="municipal-brand__name" translate="no">ALERVI</span>
        <span className="municipal-brand__description">{description}</span>
      </span>
    </>
  );
}

import type { NextConfig } from "next";
import "./src/config/env";

const nextConfig: NextConfig = {
  devIndicators: false,
  turbopack: {
    root: __dirname,
    rules: {
      // Solo la hoja global usa Tailwind. Si la regla alcanzara también los
      // *.module.css, `as: "*.css"` los convertiría en CSS global sin clases.
      "*.css": {
        condition: { path: /(^|\/)src\/app\/globals\.css$/ },
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;

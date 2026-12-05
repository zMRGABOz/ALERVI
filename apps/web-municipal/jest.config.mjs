import nextJest from "next/jest.js";

const createJestConfig = nextJest({
  dir: "./",
});

/** @type {import("jest").Config} */
const config = {
  coverageProvider: "v8",
  testEnvironment: "jsdom",
  setupFilesAfterEnv: ["<rootDir>/jest.setup.ts"],
  moduleNameMapper: {
    "^@/(.*)$": "<rootDir>/src/$1",
  },
  testMatch: ["<rootDir>/src/__tests__/**/*.test.{ts,tsx}"],
  collectCoverageFrom: [
    "src/components/FichaTerreno/**/*.{ts,tsx}",
    "!src/components/FichaTerreno/types.ts",
    "src/services/**/*.{ts,tsx}",
    "src/config/**/*.{ts,tsx}",
    "src/hooks/**/*.{ts,tsx}",
  ],
  coverageThreshold: {
    global: {
      lines: 80,
      branches: 80,
    },
  },
};

export default createJestConfig(config);

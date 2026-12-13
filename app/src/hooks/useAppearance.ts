import { useEffect, useState } from "react";
import { currentAppearance, onAppearance, type Appearance } from "../lib/appearance";

/** Apariencia actual (se actualiza al cambiarla en Ajustes o desde otro dispositivo). */
export function useAppearance(): Appearance {
  const [value, setValue] = useState(currentAppearance);
  useEffect(() => onAppearance(setValue), []);
  return value;
}

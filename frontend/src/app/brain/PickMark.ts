import {createContext} from "react";

export const PickMark = createContext<(label: string) => void>(() => {});
export const ExactValues = createContext(new Map<string,string>());

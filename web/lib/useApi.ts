"use client";

import { useEffect, useState } from "react";

import { getApi, type TellerApi } from "./api";

export function useApi(): TellerApi | null {
  const [api, setApi] = useState<TellerApi | null>(null);
  useEffect(() => {
    void getApi().then(setApi);
  }, []);
  return api;
}

export const MOCK = process.env.NEXT_PUBLIC_TELLER_MOCK === "1";

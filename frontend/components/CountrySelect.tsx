"use client";

import { useSyncExternalStore } from "react";
import { COUNTRIES } from "@/lib/countries";

const never = () => () => {};

export function CountrySelect({ value, onChange }: { value: string; onChange: (country: string) => void }) {
  // Country names can differ between Node and the browser, so list them only in the browser.
  const inBrowser = useSyncExternalStore(never, () => true, () => false);
  return (
    <label>
      Country
      <select name="country" autoComplete="country" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Prefer not to say</option>
        {inBrowser && COUNTRIES.map(({ code, name }) => <option key={code} value={code}>{name}</option>)}
      </select>
      <small>Used to show the right helplines.</small>
    </label>
  );
}

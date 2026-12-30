/**
 * Stands in for the whole dashboard while the hub refuses the address in the
 * address bar (issue 1447): every call fails alike there, so one page says
 * what to do instead of an error on each card.
 */
import type { ReactNode } from "react";

import { useMessages } from "../lib/i18n";
import { useUnknownAddress } from "../lib/unknownAddress";
import { ErrorIcon } from "../shell/icons";
import { EmptyState } from "./EmptyState";
import { unknownAddressMessages } from "./UnknownAddress.messages";

export function UnknownAddressGate({ children }: { children: ReactNode }) {
  const t = useMessages(unknownAddressMessages);
  const detail = useUnknownAddress();
  if (!detail) return <>{children}</>;
  return (
    <main>
      <EmptyState mark={<ErrorIcon className="icon icon--xl" />} title={t.title}>
        {detail}
      </EmptyState>
    </main>
  );
}

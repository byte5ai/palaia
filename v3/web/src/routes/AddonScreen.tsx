/**
 * The page of a container add-on that has a screen (issue 493). What it
 * shows depends on the add-on (issue 1316):
 *
 * - palaia's managed browser: its screen, where the owner signs in to the
 *   sites their AI apps should use; the browser keeps those sign-ins.
 * - palaia's Phone: the dashboard's own controls (`phone/PhoneControls`), or
 *   its screen when the installed image is too old for them.
 * - any other add-on: its screen, without advice on what to do there.
 *
 * The add-on is told apart by its place in palaia's official catalog, never
 * by its name, which anyone can choose.
 *
 * The VNC client is noVNC, bundled into this build. The hub relays only
 * messages from the add-on (`palaia_hub.market.screen`); nothing the add-on
 * serves runs on the dashboard's origin.
 */
import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { LinkButton, PageHeader } from "../components";
import { addonScreenPath, api, type InstalledAddon } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { addonScreenMessages } from "./AddonScreen.messages";
import { AddonScreenViewer } from "./AddonScreenViewer";
import { PhoneControls } from "./phone/PhoneControls";
import "./addons.css";

type Flow = "browser" | "phone" | "screen";

/** The add-ons with a page of their own, by their id in palaia's catalog. */
const FLOWS = new Map<string, Flow>([
  ["palaia.browser", "browser"],
  ["palaia.phone", "phone"],
]);

function flowOf(addon: InstalledAddon | null): Flow {
  if (addon?.provenance !== "official") return "screen";
  return FLOWS.get(addon.entry_id) ?? "screen";
}

export function AddonScreen() {
  const { key = "" } = useParams();
  // Another add-on is another page: nothing of the last one stays.
  return <AddonPage key={key} upstreamKey={key} />;
}

function AddonPage({ upstreamKey }: { upstreamKey: string }) {
  const t = useMessages(addonScreenMessages);
  // `undefined` while the list loads: which page to show, and so which
  // connection to open, is only known after it.
  const [addon, setAddon] = useState<InstalledAddon | null | undefined>(undefined);
  const [withoutControls, setWithoutControls] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .listInstalledAddons()
      .then((list) => list.find((item) => item.upstream_key === upstreamKey) ?? null)
      // The screen itself still works without the list.
      .catch(() => null)
      .then((found) => {
        if (!cancelled) setAddon(found);
      });
    return () => {
      cancelled = true;
    };
  }, [upstreamKey]);

  const showScreen = useCallback(() => setWithoutControls(true), []);
  const path = addonScreenPath(upstreamKey);
  const flow = flowOf(addon ?? null);
  const native = flow === "phone" && !withoutControls;
  const screenTitle = addon ? t.title(addon.name) : t.untitled;
  const description = { browser: t.description, phone: t.phoneDescription, screen: t.neutral };
  return (
    <>
      <PageHeader
        title={native && addon ? addon.name : screenTitle}
        description={
          addon === undefined
            ? undefined
            : description[flow === "phone" && !native ? "screen" : flow]
        }
        back={{ to: "/add-ons", label: t.back }}
        actions={
          <LinkButton to="/add-ons" variant="secondary">
            {t.done}
          </LinkButton>
        }
      />
      {addon === undefined ? (
        <p className="addons-screen__status" role="status" aria-live="polite">
          {t.connecting}
        </p>
      ) : native ? (
        <PhoneControls path={path} upstreamKey={addon?.upstream_key} onNoControls={showScreen} />
      ) : (
        <AddonScreenViewer
          path={path}
          label={addon ? t.screenLabel(addon.name) : t.untitled}
          // The add-on may have been updated meanwhile: ask for its controls again.
          onReconnect={flow === "phone" ? () => setWithoutControls(false) : undefined}
        />
      )}
    </>
  );
}

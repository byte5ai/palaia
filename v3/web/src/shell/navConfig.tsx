import type { ComponentType, SVGProps } from "react";

import {
  AutomationsIcon,
  ClientsIcon,
  ExplorerIcon,
  HomeIcon,
  MarketplaceIcon,
  SettingsIcon,
  SparkleIcon,
  VaultsIcon,
} from "./icons";

export interface NavItemConfig {
  path: string;
  /** The item's name in the shell's catalog (`Shell.messages.ts`). */
  labelKey:
    | "navOverview"
    | "navMemories"
    | "navAiApps"
    | "navAgentRules"
    | "navAddOns"
    | "navAutomations"
    | "navAgents"
    | "navSettings";
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  /** Match the path exactly (Overview), not as a prefix. */
  end?: boolean;
  /** A live count from the event stream next to the item: memory notes
   * written since the page was opened (SPEC-109: a change on disk updates
   * the count without a reload). */
  liveBadge?: "vaultChanges";
}

/**
 * Seven places, organised around what people do: see whether palaia is
 * fine, find what it remembered, connect AI apps, tell them the rules
 * they follow (SPEC-710), add tools, automate, and let agents work on
 * their own (SPEC-704).
 * Everything about the server itself is under Settings, at the bottom.
 */
export const NAV_ITEMS: NavItemConfig[] = [
  { path: "/", labelKey: "navOverview", icon: HomeIcon, end: true },
  { path: "/memories", labelKey: "navMemories", icon: VaultsIcon, liveBadge: "vaultChanges" },
  { path: "/apps", labelKey: "navAiApps", icon: ClientsIcon },
  { path: "/agent-rules", labelKey: "navAgentRules", icon: ExplorerIcon },
  { path: "/add-ons", labelKey: "navAddOns", icon: MarketplaceIcon },
  { path: "/automations", labelKey: "navAutomations", icon: AutomationsIcon },
  { path: "/agents", labelKey: "navAgents", icon: SparkleIcon },
];

export const SETTINGS_ITEM: NavItemConfig = {
  path: "/settings",
  labelKey: "navSettings",
  icon: SettingsIcon,
};

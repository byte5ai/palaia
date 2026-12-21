import { lazy } from "react";

// Issue 406: every screen used to be imported eagerly, so the first paint
// downloaded one ~460 kB bundle. Home and the shell stay in the entry chunk
// (they are the first paint); every other screen — and what only it
// imports, such as the SKILL.md sources the connect panels inline — loads
// when its route is first visited.
export const AddonScreen = lazy(() =>
  import("./AddonScreen").then((m) => ({ default: m.AddonScreen })),
);
export const Activity = lazy(() =>
  import("./settings/Activity").then((m) => ({ default: m.Activity })),
);
export const About = lazy(() =>
  import("./settings/About").then((m) => ({ default: m.About })),
);
export const AgentRules = lazy(() =>
  import("./agentRules/AgentRules").then((m) => ({ default: m.AgentRules })),
);
export const AiApps = lazy(() =>
  import("./AiApps").then((m) => ({ default: m.AiApps })),
);
export const AiTools = lazy(() =>
  import("./settings/AiTools").then((m) => ({ default: m.AiTools })),
);
export const Agents = lazy(() =>
  import("./Agents").then((m) => ({ default: m.Agents })),
);
export const PalaiaAgents = lazy(() =>
  import("./PalaiaAgents").then((m) => ({ default: m.PalaiaAgents })),
);
export const Automations = lazy(() =>
  import("./Automations").then((m) => ({ default: m.Automations })),
);
export const Backups = lazy(() =>
  import("./Backups").then((m) => ({ default: m.Backups })),
);
export const Clients = lazy(() =>
  import("./Clients").then((m) => ({ default: m.Clients })),
);
export const Consolidation = lazy(() =>
  import("./consolidation/Consolidation").then((m) => ({ default: m.Consolidation })),
);
export const Devices = lazy(() =>
  import("./settings/Devices").then((m) => ({ default: m.Devices })),
);
export const DeviceConfirm = lazy(() =>
  import("./settings/Devices").then((m) => ({ default: m.DeviceConfirm })),
);
export const Explorer = lazy(() =>
  import("./Explorer").then((m) => ({ default: m.Explorer })),
);
export const Exposure = lazy(() =>
  import("./Exposure").then((m) => ({ default: m.Exposure })),
);
export const ImportMemories = lazy(() =>
  import("./ImportMemories").then((m) => ({ default: m.ImportMemories })),
);
export const Marketplace = lazy(() =>
  import("./Marketplace").then((m) => ({ default: m.Marketplace })),
);
export const Memories = lazy(() =>
  import("./Memories").then((m) => ({ default: m.Memories })),
);
export const Model = lazy(() =>
  import("./settings/Model").then((m) => ({ default: m.Model })),
);
export const NetworkRoute = lazy(() =>
  import("./settings/NetworkRoute").then((m) => ({ default: m.NetworkRoute })),
);
export const Onboarding = lazy(() =>
  import("./onboarding/Onboarding").then((m) => ({ default: m.Onboarding })),
);
export const TidyUp = lazy(() =>
  import("./tidyup/TidyUp").then((m) => ({ default: m.TidyUp })),
);
export const Credentials = lazy(() =>
  import("./Credentials").then((m) => ({ default: m.Credentials })),
);
export const ReviewQueue = lazy(() =>
  import("./ReviewQueue").then((m) => ({ default: m.ReviewQueue })),
);
export const SettingsHub = lazy(() =>
  import("./settings/SettingsHub").then((m) => ({ default: m.SettingsHub })),
);
export const Telegram = lazy(() =>
  import("./Telegram").then((m) => ({ default: m.Telegram })),
);
export const ToolProfiles = lazy(() =>
  import("./ToolProfiles").then((m) => ({ default: m.ToolProfiles })),
);
export const Updates = lazy(() =>
  import("./settings/Updates").then((m) => ({ default: m.Updates })),
);

import { Suspense } from "react";
import { createBrowserRouter, type RouteObject } from "react-router-dom";

import { AppShell, type PageHandle } from "../shell/AppShell";
import { type PageTitleKey, pageTitlesMessages } from "../shell/PageTitles.messages";
import { Home } from "./Home";
import {
  About,
  Activity,
  AddonScreen,
  AgentRules,
  Agents,
  AiApps,
  AiTools,
  Automations,
  Backups,
  Clients,
  Consolidation,
  Credentials,
  DeviceConfirm,
  Devices,
  Explorer,
  Exposure,
  ImportMemories,
  Marketplace,
  Memories,
  Model,
  NetworkRoute,
  Onboarding,
  PalaiaAgents,
  ReviewQueue,
  SettingsHub,
  Telegram,
  TidyUp,
  ToolProfiles,
  Updates,
} from "./lazyScreens";
import { Redirect } from "./Redirect";
import { NotFound, RouteError } from "./RouteError";
import { ScreenLoading } from "./ScreenLoading";
import { SettingsLayout } from "./settings/SettingsLayout";

/** Old address → new address (issue 570). Bookmarks, links in older docs and the
 * MCP apps' "open in the dashboard" links keep working; the query string and
 * hash travel along. */
export const REDIRECTS: Record<string, string> = {
  "/explorer": "/memories",
  "/review-queue": "/memories/review",
  "/clients": "/apps",
  "/tools": "/settings/advanced",
  "/marketplace": "/add-ons",
  "/exposure": "/settings/access",
  "/backups": "/settings/backups",
  "/telegram": "/settings/telegram",
};

/** Every page renders its own `PageHeader` (title, one line, its primary
 * action); the handle's title names the browser tab (in the page's language: `titleKey`). */
function page(titleKey: PageTitleKey): { handle: PageHandle } {
  return { handle: { title: pageTitlesMessages.byLocale.en[titleKey], titleKey, ownHeader: true } };
}

/** The route table — exported so tests can mount it in a memory router. */
export const routes: RouteObject[] = [
  // First-run setup is a full-page flow outside the app shell.
  {
    path: "/onboarding",
    element: (
      <Suspense fallback={<ScreenLoading />}>
        <Onboarding />
      </Suspense>
    ),
    errorElement: <RouteError />,
  },
  // "Set up tidying" (issue 1221) reuses the setup's steps, so it is a
  // full-page flow too.
  {
    path: "/tidy-up",
    element: (
      <Suspense fallback={<ScreenLoading />}>
        <TidyUp />
      </Suspense>
    ),
    errorElement: <RouteError />,
  },
  {
    path: "/",
    element: <AppShell />,
    // Issue 379: an error the shell itself cannot render past still gets
    // a page in our words rather than React Router's default one.
    errorElement: <RouteError />,
    children: [
      {
        // A pathless layer so a screen that throws — or a URL nothing
        // matches — renders its message *inside* the shell (issue 379).
        errorElement: <RouteError />,
        children: [
          { index: true, element: <Home />, ...page("overview") },
          {
            path: "memories",
            element: <Memories />,
            ...page("memories"),
            children: [
              { index: true, element: <Explorer /> },
              { path: "review", element: <ReviewQueue /> },
              { path: "consolidation", element: <Consolidation /> },
            ],
          },
          {
            // Issue 739: its own page, not a tab, because it speaks the
            // browser's language and the Memories tabs do not yet.
            path: "memories/import",
            element: <ImportMemories />,
            ...page("importMemory"),
          },
          {
            path: "apps",
            element: <AiApps />,
            ...page("aiApps"),
            children: [
              { index: true, element: <Clients /> },
              { path: "sessions", element: <Agents /> },
            ],
          },
          {
            // SPEC-710: rules every AI app follows, next to AI apps.
            path: "agent-rules",
            element: <AgentRules />,
            ...page("agentRules"),
          },
          {
            path: "add-ons",
            element: <Marketplace />,
            ...page("addOns"),
          },
          {
            // Issue 493: an add-on's screen (the managed browser's sign-in view).
            path: "add-ons/:key/screen",
            element: <AddonScreen />,
            ...page("addOnScreen"),
          },
          {
            // SPEC-705: where a device's sign-in link points. Outside
            // Settings, so the link stays short and Settings' navigation
            // lists only its areas.
            path: "devices/confirm",
            element: <DeviceConfirm />,
            ...page("signInDevice"),
          },
          {
            path: "automations",
            element: <Automations />,
            ...page("automations"),
          },
          {
            // SPEC-704: palaia agents. Until then `/agents` led to Live
            // sessions (issue 570), which lives at /apps/sessions.
            path: "agents",
            element: <PalaiaAgents />,
            ...page("agents"),
          },
          {
            path: "settings",
            element: <SettingsLayout />,
            children: [
              { index: true, element: <SettingsHub />, ...page("settings") },
              {
                path: "access",
                element: <Exposure />,
                ...page("access"),
              },
              {
                // SPEC-709: how everything palaia runs reaches the internet.
                path: "network",
                element: <NetworkRoute />,
                ...page("network"),
              },
              {
                path: "devices",
                element: <Devices />,
                ...page("devices"),
              },
              {
                path: "backups",
                element: <Backups />,
                ...page("backups"),
              },
              {
                path: "telegram",
                element: <Telegram />,
                ...page("telegram"),
              },
              {
                // SPEC-705: API keys agents use without seeing them.
                path: "credentials",
                element: <Credentials />,
                ...page("credentials"),
              },
              {
                path: "ai-tools",
                element: <AiTools />,
                ...page("aiTools"),
              },
              {
                path: "model",
                element: <Model />,
                ...page("model"),
              },
              {
                path: "advanced",
                element: <ToolProfiles />,
                ...page("advanced"),
              },
              {
                path: "activity",
                element: <Activity />,
                ...page("activity"),
              },
              {
                path: "updates",
                element: <Updates />,
                ...page("updates"),
              },
              {
                path: "about",
                element: <About />,
                ...page("about"),
              },
            ],
          },
          ...Object.entries(REDIRECTS).map(([from, to]) => ({
            path: from.slice(1),
            element: <Redirect to={to} />,
          })),
          { path: "*", element: <NotFound />, ...page("notFound") },
        ],
      },
    ],
  },
];

export const router = createBrowserRouter(routes);

/**
 * Settings: the areas as a navigation next to the area that is open, so
 * moving between them is one click and the page uses its width. Below
 * 1024 px the navigation is a row of tabs above the area; the row scrolls
 * sideways, so it keeps the open area in view and fades at the edge behind
 * which it continues (issue 1373).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useOutletContext } from "react-router-dom";

import type { EventStreamState } from "../../lib/events";
import { messagesFor, useLocale } from "../../lib/i18n";
import "../settings.css";
import { settingsAreas } from "./settingsAreas";
import { settingsAreasMessages } from "./settingsAreas.messages";

export function SettingsLayout() {
  const stream = useOutletContext<EventStreamState | undefined>();
  const locale = useLocale();
  const t = messagesFor(settingsAreasMessages, locale);
  const { pathname } = useLocation();
  const navRef = useRef<HTMLElement>(null);
  const [more, setMore] = useState({ before: false, after: false });

  const measure = useCallback(() => {
    const nav = navRef.current;
    if (!nav) return;
    // One pixel of slack: scaled screens report fractions.
    const before = nav.scrollLeft > 1;
    const after = nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 1;
    setMore((now) => (now.before === before && now.after === after ? now : { before, after }));
  }, []);

  useEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const reveal = () => {
      const open = nav.querySelector<HTMLElement>('[aria-current="page"]');
      if (open) nav.scrollLeft = open.offsetLeft - (nav.clientWidth - open.offsetWidth) / 2;
      measure();
    };
    reveal();
    window.addEventListener("resize", reveal);
    return () => window.removeEventListener("resize", reveal);
  }, [pathname, locale, measure]);

  return (
    <div className="settings-layout">
      <nav
        ref={navRef}
        className={[
          "settings-nav",
          more.before ? "settings-nav--before" : "",
          more.after ? "settings-nav--after" : "",
        ]
          .filter(Boolean)
          .join(" ")}
        aria-label={t.navLabel}
        onScroll={measure}
      >
        {settingsAreas(locale).map((area) => (
          <NavLink
            key={area.to}
            to={area.to}
            end={area.end}
            className={({ isActive }) =>
              isActive ? "settings-nav__item settings-nav__item--on" : "settings-nav__item"
            }
          >
            {area.label}
          </NavLink>
        ))}
      </nav>
      <div className="settings-layout__area">
        <Outlet context={stream} />
      </div>
    </div>
  );
}

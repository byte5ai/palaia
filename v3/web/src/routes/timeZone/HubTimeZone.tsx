/**
 * Which clock a schedule means (issue 1365): the zone and its current time,
 * next to every schedule field, with the way to change it right there. A hub
 * nobody chose a zone for keeps its server's, and says so where that is not
 * the clock of the person looking at it.
 */
import { useState } from "react";

import { Button } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { ListRow } from "../../components/ListRow";
import { useMessages } from "../../lib/i18n";
import { ClockIcon } from "../../shell/icons";
import { hubTimeZoneMessages } from "./HubTimeZone.messages";
import { browserZone, type HubTime, runsElsewhere, useHubTime, zoneNames } from "./useHubTime";

/** Every zone, and the server's own. */
export function ZoneSelect({
  value,
  serverZone,
  onChange,
  disabled = false,
  labelledBy,
}: {
  value: string | null;
  serverZone: string;
  onChange: (zone: string | null) => void;
  disabled?: boolean;
  labelledBy?: string;
}) {
  const t = useMessages(hubTimeZoneMessages);
  return (
    <select
      className="input"
      aria-label={labelledBy ? undefined : t.title}
      aria-labelledby={labelledBy}
      value={value ?? ""}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value || null)}
    >
      <option value="">{value === null ? t.serverZone(serverZone) : t.serverZoneUnnamed}</option>
      {zoneNames(browserZone(), value).map((name) => (
        <option key={name} value={name}>
          {name}
        </option>
      ))}
    </select>
  );
}

/** Under a schedule field: whose clock it means. */
export function ScheduleZone({ own = null }: { own?: string | null }) {
  const hub = useHubTime();
  const t = useMessages(hubTimeZoneMessages);
  if (own) return <p className="field__hint">{t.ownZone(own)}</p>;
  return <ScheduleZoneOf hub={hub} />;
}

export function ScheduleZoneOf({ hub }: { hub: HubTime }) {
  const t = useMessages(hubTimeZoneMessages);
  const [changing, setChanging] = useState(false);
  if (hub.state === "off" || hub.state === "loading") return null;
  if (hub.time === null) {
    return (
      <p className="field__error" role="alert">
        {t.loadFailed} {hub.error}{" "}
        <Button size="sm" variant="plain" onClick={hub.reload}>
          {t.tryAgain}
        </Button>
      </p>
    );
  }
  const { time } = hub;
  const zone = browserZone();
  const error = hub.error ? (
    <p className="field__error" role="alert">
      {hub.error}
    </p>
  ) : null;
  const select = changing ? (
    <ZoneSelect
      value={time.timezone}
      serverZone={time.zone}
      disabled={hub.saving}
      onChange={(next) => {
        void hub.choose(next).then((saved) => {
          if (saved) setChanging(false);
        });
      }}
    />
  ) : null;
  if (zone !== null && runsElsewhere(time, zone)) {
    return (
      <Callout
        tone="warn"
        title={t.elsewhereTitle(time.zone)}
        actions={
          <>
            <Button size="sm" loading={hub.saving} onClick={() => void hub.choose(zone)}>
              {t.use(zone)}
            </Button>
            {changing ? null : (
              <Button size="sm" variant="plain" onClick={() => setChanging(true)}>
                {t.otherZone}
              </Button>
            )}
          </>
        }
      >
        <p>{t.elsewhereText(hub.clock)}</p>
        {select}
        {error}
      </Callout>
    );
  }
  return (
    <div className="stack stack--2">
      <p className="field__hint">
        {t.line(time.zone, hub.clock)}{" "}
        {changing ? null : (
          <Button size="sm" variant="plain" onClick={() => setChanging(true)}>
            {t.change}
          </Button>
        )}
      </p>
      {select}
      {changing ? <p className="field__hint">{t.everySchedule}</p> : null}
      {error}
    </div>
  );
}

/** Setup: the browser's zone is proposed, and kept with the step's answer
 * (`zoneToKeep`), so a new palaia never starts on the container's clock. */
export function SetupZone({
  hub,
  value,
  onChange,
}: {
  hub: HubTime;
  value: string | null;
  onChange: (zone: string | null) => void;
}) {
  const t = useMessages(hubTimeZoneMessages);
  if (hub.state !== "ready" || hub.time === null) return <ScheduleZoneOf hub={hub} />;
  return (
    <label className="stack stack--2">
      <span className="field__label">{t.title}</span>
      <ZoneSelect value={value} serverZone={hub.time.zone} onChange={onChange} />
      <span className="field__hint">{t.everySchedule}</span>
    </label>
  );
}

/** The row in Settings. */
export function TimeZoneRow() {
  const hub = useHubTime();
  const t = useMessages(hubTimeZoneMessages);
  if (hub.state === "off") return null;
  return (
    <ListRow
      setting
      icon={<ClockIcon className="icon" />}
      title={t.title}
      labelId="time-zone-label"
      description={
        hub.error ??
        (hub.time ? t.rowText(hub.time.zone, hub.clock) : t.loading)
      }
      trailing={
        hub.time ? (
          <ZoneSelect
            labelledBy="time-zone-label"
            value={hub.time.timezone}
            serverZone={hub.time.zone}
            disabled={hub.saving}
            onChange={(zone) => void hub.choose(zone)}
          />
        ) : hub.state === "error" ? (
          <Button size="sm" onClick={hub.reload}>
            {t.tryAgain}
          </Button>
        ) : null
      }
    />
  );
}

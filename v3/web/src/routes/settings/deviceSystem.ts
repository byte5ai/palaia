/** A device's system in words, shared by Settings › Devices and Agent
 * rules › Computers. */
import type { devicesMessages } from "./Devices.messages";

type Text = (typeof devicesMessages)["byLocale"]["en"];

/** "macOS · Apple silicon" for a device's `platform` (`darwin-arm64`). */
export function systemName(platform: string, t: Text): string {
  const [os, arch] = platform.split("-", 2);
  return arch ? `${t.os(os)} · ${t.arch(arch)}` : t.os(platform);
}

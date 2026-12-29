/**
 * The tab an outside service's sign-in page opens in.
 *
 * A browser lets a page open a tab only right after a click, but palaia has
 * to ask the hub for the service's address first. So the tab opens with the
 * click, says what it waits for, and goes to the service once the address is
 * known. The service never gets a handle to the dashboard (`opener`).
 */
export interface ServiceTab {
  /** Go to the service's page; false when the tab is gone. */
  show: (url: string) => boolean;
  /** Close it while it still waits. Once it shows the service's page only the
   * page the service returns to can: that one closes itself. */
  close: () => void;
}

/** Opens the tab, or returns `null` when the browser blocks it. */
export function openServiceTab(waitingText: string): ServiceTab | null {
  const tab = window.open("about:blank", "_blank");
  if (!tab) return null;
  tab.opener = null;
  tab.document.title = "palaia";
  tab.document.body.textContent = waitingText;
  return {
    show(url) {
      if (tab.closed) return false;
      tab.location.replace(url);
      return true;
    },
    close() {
      tab.close();
    },
  };
}

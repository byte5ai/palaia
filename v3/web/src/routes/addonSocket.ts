/**
 * An add-on's WebSocket through the hub (issues 493, 1316). It opens only
 * with a one-time ticket for this path, fetched just before
 * (`POST /api/ws-tickets`), so every connection takes a new one. Rejects
 * with the API's error when the hub refuses the ticket.
 */
import { api } from "../lib/api/client";

export async function openAddonSocket(path: string): Promise<WebSocket> {
  const { ticket } = await api.issueWebSocketTicket(path);
  // The same host the dashboard came from.
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return new WebSocket(
    `${scheme}://${window.location.host}${path}?ticket=${encodeURIComponent(ticket)}`,
  );
}

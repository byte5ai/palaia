/** What the forms know about Telegram chats, see `TelegramChatField.tsx`. */
import type { TelegramRecentMessage } from "../lib/api/client";

/** The routing wildcard: every chat the bot receives from, or every AI app. */
export const EVERY = "*";

export interface Option {
  value: string;
  label: string;
}

/** Whether the hub accepts `text` as one chat: a number of at most 19 digits
 * or a public name. */
export function isChat(text: string): boolean {
  return /^(-?[1-9]\d{0,18}|@[A-Za-z0-9_]{5,32})$/.test(text);
}

/** The chats that wrote to `bot`, newest first. A rule names a chat by its
 * number; the public name is only what a person reads, because it can move to
 * somebody else (issue 1391). */
export function chatsOf(recent: TelegramRecentMessage[], bot: string, named: (type: string, chat: string) => string): Option[] {
  const found = new Map<string, string>();
  for (const entry of recent) {
    if (entry.bot !== bot) continue;
    const id = String(entry.chat_id);
    if (!found.has(id)) found.set(id, named(entry.chat_type, entry.chat_username ? `@${entry.chat_username}` : id));
  }
  return [...found].map(([value, label]) => ({ value, label }));
}

/** The number of the chat a rule goes by its public name for, if exactly one
 * chat that wrote to the bot had that name; else `chat` as it is. */
export function byNumber(recent: TelegramRecentMessage[], bot: string, chat: string): string {
  if (!chat.startsWith("@")) return chat;
  const name = chat.slice(1).toLowerCase();
  const ids = new Set(
    recent
      .filter((entry) => entry.bot === bot && entry.chat_username?.toLowerCase() === name)
      .map((entry) => String(entry.chat_id)),
  );
  return ids.size === 1 ? [...ids][0]! : chat;
}

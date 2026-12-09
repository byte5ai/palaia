/** The part of noVNC's RFB client the add-on screen uses (issue 493).
 * The package ships no type declarations; this names only what
 * `routes/AddonScreen.tsx` calls, so a use beyond it fails the type check. */
declare module "@novnc/novnc" {
  export interface RfbOptions {
    shared?: boolean;
    wsProtocols?: string[];
  }

  export default class RFB extends EventTarget {
    constructor(target: HTMLElement, urlOrChannel: string | WebSocket, options?: RfbOptions);
    scaleViewport: boolean;
    resizeSession: boolean;
    focusOnClick: boolean;
    focus(): void;
    disconnect(): void;
  }
}

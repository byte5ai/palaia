import { useState } from "react";

import { useMessages } from "../../lib/i18n";
import { importMessages } from "./messages";

/** A place to drop an export file on, or to choose one. */
export function FileDrop({
  title,
  text,
  disabled,
  onFile,
}: {
  title: string;
  text: string;
  disabled: boolean;
  onFile: (file: File) => void;
}) {
  const t = useMessages(importMessages);
  const [over, setOver] = useState(false);
  return (
    <div
      className={over ? "import-drop import-drop--over" : "import-drop"}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        const file = event.dataTransfer.files[0];
        if (file && !disabled) onFile(file);
      }}
    >
      <div className="import-row__main">
        <p className="t-strong">{title}</p>
        <p className="t-sm t-muted">{text}</p>
      </div>
      <label className="btn import-drop__pick">
        {t.chooseFile}
        <input
          type="file"
          className="sr-only"
          disabled={disabled}
          onChange={(event) => {
            const file = event.target.files?.[0];
            // The same file can be chosen again after a problem.
            event.target.value = "";
            if (file) onFile(file);
          }}
        />
      </label>
    </div>
  );
}

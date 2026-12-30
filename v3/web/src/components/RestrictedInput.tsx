/**
 * The fields that accept only certain input (docs/design/system.md §2.1).
 * They all behave the same way:
 *
 * 1. What can be put right without a guess is put right while typing: the
 *    field always shows what will be saved.
 * 2. Everything else is said at the field when the person leaves it, never
 *    while they are still typing the first time, and goes away as soon as
 *    the value is right.
 */
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { useLocale, useMessages } from "../lib/i18n";
import { Field, Input, type InputProps } from "./Field";
import { fieldMessages } from "./Field.messages";
import { isAmount, isWebAddress, toName, toNumberText, twoAmounts, wholeNumber } from "./inputRules";

type Common = Omit<InputProps, "value" | "onChange" | "min" | "max" | "maxLength" | "invalid"> & {
  label: ReactNode;
  hint?: ReactNode;
  /** Something only the form knows, such as "this name is taken". */
  error?: ReactNode;
  optional?: boolean;
  value: string;
  onValue: (value: string) => void;
};

/** The behaviour itself. Use it directly only for a rule no component below
 * covers; `problem` returns the sentence to show, or `undefined`. */
export function RestrictedInput({
  label,
  hint,
  error,
  optional,
  value,
  onValue,
  convert = (raw) => raw,
  problem,
  needed = false,
  onBlur,
  ...rest
}: Common & {
  convert?: (raw: string) => string;
  problem?: (value: string) => ReactNode;
  /** Check an empty field too. */
  needed?: boolean;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [left, setLeft] = useState(false);
  // An accent or a character of an input method is still being composed.
  const [composing, setComposing] = useState<string | null>(null);
  const [caret, setCaret] = useState<{ at: number } | null>(null);

  // Putting the text right would otherwise send the cursor to the end.
  useLayoutEffect(() => {
    if (caret) input.current?.setSelectionRange(caret.at, caret.at);
  }, [caret]);

  function take(element: HTMLInputElement) {
    const raw = element.value;
    const next = convert(raw);
    if (next !== raw) {
      setCaret({ at: convert(raw.slice(0, element.selectionStart ?? raw.length)).length });
    }
    onValue(next);
  }

  const shown = error || (left && (needed || value.trim() !== "") ? problem?.(value) : undefined) || undefined;
  return (
    <Field label={label} hint={hint} error={shown} optional={optional} controlId={id}>
      <Input
        id={id}
        ref={input}
        autoComplete="off"
        spellCheck={false}
        {...rest}
        invalid={Boolean(shown)}
        value={composing ?? value}
        onCompositionStart={(event) => setComposing(event.currentTarget.value)}
        onCompositionEnd={(event) => {
          setComposing(null);
          take(event.currentTarget);
        }}
        onChange={(event) => {
          if (composing !== null) setComposing(event.target.value);
          else take(event.target);
        }}
        onBlur={(event) => {
          setLeft(true);
          onBlur?.(event);
        }}
      />
    </Field>
  );
}

/** A technical name (bot, agent, memory, credential, target, project). */
export function NameInput({
  underscore = false,
  max,
  ...rest
}: Common & {
  /** Whether the hub accepts `_` in this name. */
  underscore?: boolean;
  /** The longest name the hub accepts. */
  max: number;
}) {
  return (
    <RestrictedInput
      autoCapitalize="none"
      {...rest}
      convert={(raw) => toName(raw, { underscore, max })}
    />
  );
}

/** A whole number from `min` to `max`. */
export function NumberInput({ min, max, className, ...rest }: Common & { min: number; max?: number }) {
  const t = useMessages(fieldMessages);
  const locale = useLocale();
  const say = (value: number) => value.toLocaleString(locale);
  return (
    <RestrictedInput
      inputMode="numeric"
      className={["input--short", className].filter(Boolean).join(" ")}
      {...rest}
      needed={!rest.optional}
      convert={toNumberText}
      problem={(value) =>
        wholeNumber(value, min, max) !== null
          ? undefined
          : max === undefined
            ? t.atLeast(say(min))
            : t.between(say(min), say(max))
      }
    />
  );
}

/** `NumberInput` for a form that keeps the number itself; 0 while what is
 * typed is not between `min` and `max`. */
export function CountInput({
  value,
  onValue,
  ...rest
}: Omit<Common, "value" | "onValue"> & {
  min: number;
  max: number;
  value: number;
  onValue: (value: number) => void;
}) {
  const read = (typed: string) => wholeNumber(typed, rest.min, rest.max) ?? 0;
  const [text, setText] = useState(value ? String(value) : "");
  return (
    <NumberInput
      {...rest}
      value={read(text) === value ? text : value ? String(value) : ""}
      onValue={(next) => {
        setText(next);
        onValue(read(next));
      }}
    />
  );
}

/** An amount of 0 or more, with a decimal point or comma. */
export function AmountInput(props: Common) {
  const t = useMessages(fieldMessages);
  return (
    <RestrictedInput
      inputMode="decimal"
      {...props}
      needed={!props.optional}
      convert={toNumberText}
      problem={(value) => {
        const two = twoAmounts(value);
        if (two) return t.amountUnclear(value.trim(), two.whole, two.decimal);
        return isAmount(value) ? undefined : t.amount;
      }}
    />
  );
}

/** A web address. */
export function AddressInput({
  httpsOnly = false,
  problem,
  ...rest
}: Common & {
  httpsOnly?: boolean;
  /** A stricter rule than "a complete address". */
  problem?: (value: string) => ReactNode;
}) {
  const t = useMessages(fieldMessages);
  return (
    <RestrictedInput
      inputMode="url"
      autoCapitalize="none"
      {...rest}
      convert={(raw) => raw.replace(/\s+/g, "")}
      problem={
        problem ??
        ((value) =>
          isWebAddress(value, httpsOnly) ? undefined : httpsOnly ? t.secureAddress : t.webAddress)
      }
    />
  );
}

/** A text with a greatest length. It never cuts what the person typed or
 * pasted: it says how much is too much. */
export function LimitedText({
  max,
  rows,
  ...rest
}: Common & { max: number; /** More than one line. */ rows?: number }) {
  const t = useMessages(fieldMessages);
  const locale = useLocale();
  const id = useId();
  const { label, hint, error, optional, value, onValue, className, placeholder, readOnly, spellCheck } = rest;
  const long =
    value.trim().length > max
      ? t.tooLong(value.trim().length.toLocaleString(locale), max.toLocaleString(locale))
      : undefined;
  const shown = long ?? (error || undefined);
  if (rows === undefined) return <RestrictedInput spellCheck {...rest} error={shown} />;
  return (
    <Field label={label} hint={hint} error={shown} optional={optional} controlId={id}>
      <textarea
        id={id}
        className={["input", shown ? "input--error" : "", className ?? ""].filter(Boolean).join(" ")}
        rows={rows}
        placeholder={placeholder}
        readOnly={readOnly}
        aria-busy={rest["aria-busy"]}
        spellCheck={spellCheck}
        aria-invalid={shown ? "true" : undefined}
        value={value}
        onChange={(event) => onValue(event.target.value)}
      />
    </Field>
  );
}

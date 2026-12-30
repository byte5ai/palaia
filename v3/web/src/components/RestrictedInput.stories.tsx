import { useState } from "react";

import { AddressInput, AmountInput, LimitedText, NameInput, NumberInput } from "./RestrictedInput";

export default { title: "Forms / Restricted fields" };

export function Restricted() {
  const [name, setName] = useState("");
  const [number, setNumber] = useState("60");
  const [amount, setAmount] = useState("2.5");
  const [address, setAddress] = useState("");
  const [text, setText] = useState("");
  return (
    <div className="settings-form">
      <NameInput label="Name" hint="Lowercase letters, digits and -." max={32} value={name} onValue={setName} />
      <NumberInput label="Calls per hour" min={1} max={1000} value={number} onValue={setNumber} />
      <AmountInput label="Monthly limit" value={amount} onValue={setAmount} />
      <AddressInput label="Address" httpsOnly value={address} onValue={setAddress} />
      <LimitedText label="Reason" max={40} rows={2} value={text} onValue={setText} />
    </div>
  );
}

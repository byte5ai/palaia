import { RouterProvider } from "react-router-dom";

import { ToastProvider } from "./components";
import { UnknownAddressGate } from "./components/UnknownAddress";
import { BrowserLocaleProvider } from "./lib/LocaleProvider";
import { ThemeProvider } from "./lib/theme";
import { router } from "./routes";

function App() {
  return (
    <BrowserLocaleProvider>
      <ThemeProvider>
        <ToastProvider>
          <UnknownAddressGate>
            <RouterProvider router={router} />
          </UnknownAddressGate>
        </ToastProvider>
      </ThemeProvider>
    </BrowserLocaleProvider>
  );
}

export default App;

import { RouterProvider } from "react-router-dom";

import { ToastProvider } from "./components";
import { BrowserLocaleProvider } from "./lib/LocaleProvider";
import { ThemeProvider } from "./lib/theme";
import { router } from "./routes";

function App() {
  return (
    <BrowserLocaleProvider>
      <ThemeProvider>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </ThemeProvider>
    </BrowserLocaleProvider>
  );
}

export default App;

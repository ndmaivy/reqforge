import { BrowserRouter } from "react-router";
import { lazy } from "react";
import App from "../src/app/App";
import { RouteContent } from "../src/app/components/RouteContent";
import { LanguageProvider } from "../src/app/i18n/LanguageContext";

// Load the router and app through the same Vite module graph, as in the browser.
export default function RoutingHarness() {
  return <BrowserRouter><App /></BrowserRouter>;
}

export function createDeferredRouteProbe() {
  let resolve!: (value: { default: () => React.JSX.Element }) => void;
  let reject!: (error: Error) => void;
  let imports = 0;
  const promise = new Promise<{ default: () => React.JSX.Element }>((done, fail) => {
    resolve = done;
    reject = fail;
  });
  const Page = lazy(() => { imports += 1; return promise; });
  function Probe({ routeKey = "pending", recovered = false }) {
    return <BrowserRouter><LanguageProvider>
      <header data-testid="persistent-shell">Persistent navigation</header>
      <RouteContent routeKey={routeKey}>
        {recovered ? <p>Recovered page</p> : <Page />}
      </RouteContent>
    </LanguageProvider></BrowserRouter>;
  }
  return {
    Probe,
    resolve: () => resolve({ default: () => <p>Loaded page</p> }),
    reject: () => reject(new Error("Simulated chunk load failure")),
    get imports() { return imports; },
  };
}

import { Component, Suspense } from "react";
import type { ReactNode } from "react";
import { useLanguage } from "../i18n/LanguageContext";
import { RouteState } from "./RouteState";

interface RouteContentProps {
  children: ReactNode;
  routeKey: string;
  errorMessage: string;
}

class PageLoadBoundary extends Component<RouteContentProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidUpdate(previous: RouteContentProps) {
    if (previous.routeKey !== this.props.routeKey && this.state.failed) {
      this.setState({ failed: false });
    }
  }

  render() {
    if (this.state.failed) {
      // A stale deployment can leave a tab referring to an old chunk URL. Reload
      // retrieves current HTML instead of retrying React.lazy's cached rejection.
      return <RouteState message={this.props.errorMessage} onRetry={() => window.location.reload()} />;
    }
    return this.props.children;
  }
}

export function RouteContent({ children, routeKey }: { children: ReactNode; routeKey: string }) {
  const { tr } = useLanguage();
  return <PageLoadBoundary routeKey={routeKey} errorMessage={tr.routing.pageLoadError}>
    <Suspense fallback={<RouteState loading />}>
      {children}
    </Suspense>
  </PageLoadBoundary>;
}

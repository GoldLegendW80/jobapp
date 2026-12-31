import { Component, Suspense, type ReactNode } from "react";

/**
 * A part of a page whose code loads on its own (`lazy`): `loading` until it is there, `failed` in
 * its place when it cannot be loaded or drawn. The page around it stays, with what the person is
 * typing; without this the whole page would be replaced (src/app/page-failed.tsx).
 */
export class LazyPart extends Component<
  {
    loading?: ReactNode;
    failed?: ReactNode;
    onFail?: () => void;
    children: ReactNode;
  },
  { hasFailed: boolean }
> {
  state = { hasFailed: false };
  static getDerivedStateFromError() {
    return { hasFailed: true };
  }
  componentDidCatch() {
    this.props.onFail?.();
  }
  render() {
    const { loading = null, failed = null, children } = this.props;
    if (this.state.hasFailed) return failed;
    return <Suspense fallback={loading}>{children}</Suspense>;
  }
}

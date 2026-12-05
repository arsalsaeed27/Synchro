/** A view that throws (no WebGL context, a failed download) hands the page back to 2D. */
import { Component, type ReactNode } from 'react';

interface Props {
  readonly children: ReactNode;
  readonly onError: () => void;
}

export class ViewBoundary extends Component<Props, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override componentDidCatch(error: Error): void {
    console.error('the view failed', error);
    this.props.onError();
  }

  override render(): ReactNode {
    return this.state.failed ? null : this.props.children;
  }
}

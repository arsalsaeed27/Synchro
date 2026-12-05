import { Component, type ErrorInfo, type ReactNode } from 'react';

interface Props {
  readonly children: ReactNode;
}

interface State {
  readonly error: Error | null;
}

// SC: exception handling — the render-time `catch`: an error thrown while drawing one page shows
// a message instead of a blank screen (Java: a top-level exception handler).
export class ErrorBoundary extends Component<Props, State> {
  override state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('page crashed', error, info.componentStack);
  }

  override render(): ReactNode {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="panel m-6">
        <h1 className="mb-2 text-xl font-bold">This page stopped working</h1>
        <p className="mb-4 text-muted">{this.state.error.message}</p>
        <button
          type="button"
          className="btn-primary"
          onClick={() => {
            this.setState({ error: null });
          }}
        >
          Try again
        </button>
      </div>
    );
  }
}

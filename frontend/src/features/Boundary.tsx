import { Component, ReactNode } from "react";

/** If a page breaks, offer a way back instead of a white screen. */
export class Boundary extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };
  static getDerivedStateFromError() { return { broken: true }; }
  render() {
    if (!this.state.broken) return this.props.children;
    return <main className="page"><section className="card"><h1>Something went wrong</h1><p className="subtitle">This page could not be shown. Your saved work is safe.</p>
      <button onClick={() => { window.location.hash = ""; window.location.reload(); }}>Open it again</button></section></main>;
  }
}

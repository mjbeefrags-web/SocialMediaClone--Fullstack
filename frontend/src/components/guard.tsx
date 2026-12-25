import { Component, type ReactNode } from "react";
import { Empty } from "./ui";

/** Shows a message instead of a blank page if a screen breaks. Moving to another address clears it. */
export class Guard extends Component<{ children: ReactNode; address?: string }, { broken: boolean }> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  componentDidUpdate(before: { address?: string }) {
    if (this.state.broken && before.address !== this.props.address) this.setState({ broken: false });
  }

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <Empty title="Something broke on this page">
        <button className="button" onClick={() => location.reload()}>Reload</button>
      </Empty>
    );
  }
}

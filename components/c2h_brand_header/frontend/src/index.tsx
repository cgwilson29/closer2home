import React from "react";
import { Streamlit, StreamlitComponentBase, withStreamlitConnection } from "streamlit-component-lib";

interface Tokens {
  bg: string; panel: string; ink: string; muted: string; accent: string; rule: string;
}
interface Args {
  mode: string; emblemUrl: string; tagline: string; tokens: Tokens;
}
interface State { mode: string; }

const BAR_HEIGHT = 64;

class BrandHeader extends StreamlitComponentBase<State> {
  override state: State = { mode: (this.props.args as Args).mode ?? "Light" };

  public override componentDidMount(): void {
    // size the iframe on first paint; without this the bar can render zero-height
    // until the user touches a control (owner-reported Dec 16)
    Streamlit.setFrameHeight(BAR_HEIGHT);
  }

  private toggle = (mode: string): void => {
    this.setState({ mode });
    // sending the value triggers a script rerun carrying the new component value;
    // the app writes it to session_state["theme_mode"] for CSS injection
    Streamlit.setComponentValue(mode);
    Streamlit.setFrameHeight(BAR_HEIGHT);
  };

  public override render(): React.ReactNode {
    const args = this.props.args as Args;
    const t: Tokens = args.tokens ?? { bg: "#fff", panel: "#eee", ink: "#102A43", muted: "#526779", accent: "#E98978", rule: "#ccc" };
    const mode = this.state.mode;
    const seg = (label: string): React.ReactNode => {
      const active = mode === label;
      return (
        <button
          key={label}
          onClick={() => this.toggle(label)}
          style={{
            border: `1px solid ${active ? t.accent : t.rule}`,
            background: active ? t.accent : "transparent",
            color: active ? "#102A43" : t.muted,
            borderRadius: 999,
            padding: "6px 16px",
            fontSize: 13,
            fontWeight: 700,
            cursor: "pointer",
            fontFamily: "'Atkinson Hyperlegible', system-ui, sans-serif",
          }}
        >
          {label}
        </button>
      );
    };
    return (
      <div style={{ display: "flex", alignItems: "center", gap: 14, height: BAR_HEIGHT, padding: "0 4px", borderBottom: `3px solid ${t.accent}`, background: t.bg, fontFamily: "'Atkinson Hyperlegible', system-ui, sans-serif" }}>
        <img src={args.emblemUrl} alt="Closer2Home emblem" style={{ height: 44, width: "auto" }} />
        <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.15 }}>
          <span style={{ fontSize: 22, fontWeight: 800, color: t.ink }}>
            Closer<span style={{ color: t.accent }}>2</span>Home
          </span>
          <span style={{ fontSize: 11.5, color: t.muted }}>{args.tagline}</span>
        </div>
        <div style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
          {seg("Light")}
          {seg("Dark")}
        </div>
      </div>
    );
  }
}

withStreamlitConnection(BrandHeader)();

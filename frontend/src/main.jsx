import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import { AuthProvider } from "./lib/auth.jsx";
import "./styles.css";

class Boundary extends React.Component {
  state = { err: null };
  static getDerivedStateFromError(err) { return { err }; }
  render() {
    return this.state.err ? <div className="page"><div className="alert-box err">Something went wrong rendering this screen: {String(this.state.err.message || this.state.err)}. Reload the page.</div></div> : this.props.children;
  }
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Boundary><BrowserRouter><AuthProvider><App /></AuthProvider></BrowserRouter></Boundary>
  </React.StrictMode>
);

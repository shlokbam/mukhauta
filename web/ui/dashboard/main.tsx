import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Dashboard } from "./Dashboard";
import "../src/fonts.css";
import "../src/style.css";
import "./dashboard.css";

createRoot(document.getElementById("root")!).render(<StrictMode><Dashboard /></StrictMode>);

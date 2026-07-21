import { HashRouter, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Network, PhoneCall, ShieldCheck } from "lucide-react";

import { Workspace } from "./Workspace";
import { AccountDetailsPage } from "./AccountDetailsPage";
import { ArchitecturePage } from "./ArchitecturePage";
import { ProductDetailsPage } from "./ProductDetailsPage";

function navClass({ isActive }: { isActive: boolean }): string {
  return isActive ? "app-nav-link active" : "app-nav-link";
}

function ShellBody() {
  const location = useLocation();
  const isHome = location.pathname === "/";

  return (
    <div className="app-shell">
      <nav className="app-nav" aria-label="Primary navigation">
        <div className="app-nav-brand">
          <ShieldCheck aria-hidden="true" size={22} />
          <span>Card Advisor</span>
        </div>
        <NavLink className={navClass} end to="/">
          <PhoneCall aria-hidden="true" size={18} /> <span>Live call</span>
        </NavLink>
        <NavLink className={navClass} to="/architecture">
          <Network aria-hidden="true" size={18} /> <span>Architecture</span>
        </NavLink>
      </nav>

      <div className="app-content">
        {/* Keep the live workspace mounted at all times so the phone call and
            projection WebSocket survive navigation; only hide it off-route. */}
        <div className="workspace-host" hidden={!isHome}>
          <Workspace />
        </div>
        {!isHome ? (
          <Routes>
            <Route path="/architecture" element={<ArchitecturePage />} />
            <Route path="/account" element={<AccountDetailsPage />} />
            <Route path="/product/:productId" element={<ProductDetailsPage />} />
            <Route path="*" element={null} />
          </Routes>
        ) : null}
      </div>
    </div>
  );
}

export function AppShell() {
  return (
    <HashRouter>
      <ShellBody />
    </HashRouter>
  );
}

import type { ReactNode } from "react";
import { BrandBar } from "../brand/BrandBar";
import "./signedOut.css";

/**
 * The frame of every screen outside the login: the brand in the banner (no menu: nothing to reach
 * yet), then the page's one main region on the gray ground, its content on a card. `wide` is for
 * the welcome page, whose steps sit side by side.
 */
export function SignedOutFrame({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className="signed-out">
      <header className="shell-header">
        <div className="shell-bar">
          <BrandBar />
        </div>
      </header>
      <main className={wide ? "page signed-out-main" : "page page--narrow signed-out-main"}>
        <div className="signed-out-card">{children}</div>
      </main>
    </div>
  );
}

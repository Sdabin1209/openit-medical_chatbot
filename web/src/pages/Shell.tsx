import { useContext } from "react";
import { NavLink, Outlet } from "react-router";
import { useSession } from "../auth";
import { BrandBar } from "../brand/BrandBar";
import { LogoutContext } from "../logoutContext";

/** The frame of every screen that needs a login: the brand, navigation and a logout that is always in reach. */
export function Shell() {
  const { csrf, accountUrl } = useSession();
  const leave = useContext(LogoutContext);

  return (
    <>
      <header className="shell-header">
        <div className="shell-bar">
          <BrandBar />
          <nav aria-label="주 메뉴" className="shell-nav">
            <NavLink to="/" end>
              문진 목록
            </NavLink>
            <NavLink to="/keys">API 키</NavLink>
            {accountUrl !== null && <a href={accountUrl}>계정 설정</a>}
            <button type="button" className="button button--quiet" onClick={() => leave(csrf)}>
              로그아웃
            </button>
          </nav>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  );
}

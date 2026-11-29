import { useState } from "react";
import { NavLink, Outlet } from "react-router";
import { useSession } from "../auth";
import { logout } from "../logout";

/** The frame of every screen that needs a login: navigation and a logout that is always in reach. */
export function Shell() {
  const { csrf, accountUrl } = useSession();
  const [failed, setFailed] = useState(false);

  async function leave() {
    setFailed(false);
    try {
      await logout(csrf);
    } catch {
      setFailed(true);
    }
  }

  return (
    <>
      <header className="shell-header">
        <nav aria-label="주 메뉴" className="shell-nav">
          <NavLink to="/" end>
            문진 목록
          </NavLink>
          <NavLink to="/keys">API 키</NavLink>
          {accountUrl !== null && <a href={accountUrl}>계정 설정</a>}
          <button type="button" className="button button--quiet" onClick={() => void leave()}>
            로그아웃
          </button>
        </nav>
        {failed && <p role="alert">로그아웃하지 못했습니다. 다시 시도해 주세요.</p>}
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  );
}

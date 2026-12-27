"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { clearSession, getStoredToken, getStoredUser, getUnreadCount, SESSION_CHANGED_EVENT, type UserOut } from "@/lib/api";
import { loginHref } from "@/lib/format";
import { ROLE_LABELS, isStaffRole, type Role } from "@/lib/roles";
import { WaveMark } from "@/components/WaveMark";
import styles from "./AppHeader.module.css";

type AppHeaderProps = {
  subtitle?: string;
  /** Скрыть нижнюю навигацию (рабочее место судьи и т.п.). */
  hideBottomNav?: boolean;
};

function NavLink({
  href,
  children,
  pathname,
}: {
  href: string;
  children: React.ReactNode;
  pathname: string;
}) {
  const active = pathname === href || (href !== "/" && pathname.startsWith(href));
  return (
    <Link
      href={href}
      className={`${styles.navLink} ${active ? styles.navLinkActive : ""}`}
      aria-current={active ? "page" : undefined}
    >
      {children}
    </Link>
  );
}

export function AppHeader({ subtitle, hideBottomNav = false }: AppHeaderProps) {
  const router = useRouter();
  const pathname = usePathname() || "/";
  const [user, setUser] = useState<UserOut | null>(null);
  const [unread, setUnread] = useState(0);
  const [loginNext, setLoginNext] = useState(pathname);

  useEffect(() => {
    function refresh() {
      setUser(getStoredUser());
      const token = getStoredToken();
      if (!token) {
        setUnread(0);
        return;
      }
      void getUnreadCount(token)
        .then((count) => setUnread(count))
        .catch(() => setUnread(0));
    }
    refresh();
    setLoginNext(`${window.location.pathname}${window.location.search}${window.location.hash}`);
    window.addEventListener(SESSION_CHANGED_EVENT, refresh);
    return () => window.removeEventListener(SESSION_CHANGED_EVENT, refresh);
  }, [pathname]);

  function onLogout() {
    clearSession();
    setUser(null);
    router.push("/");
  }

  const roleLabel =
    user && user.role in ROLE_LABELS ? ROLE_LABELS[user.role as Role] : user?.role;

  const primaryLinks = (
    <>
      <NavLink href="/events" pathname={pathname}>
        События
      </NavLink>
      {user && isStaffRole(user.role) ? (
        <NavLink href="/admin/approvals" pathname={pathname}>
          Доступы
        </NavLink>
      ) : null}
      {user ? (
        <>
          <NavLink href="/notifications" pathname={pathname}>
            Уведомления
            {unread > 0 ? (
              <span className={styles.badge} aria-label={`Непрочитанных: ${unread}`}>
                {unread}
              </span>
            ) : null}
          </NavLink>
          <NavLink href="/profile" pathname={pathname}>
            Профиль
          </NavLink>
        </>
      ) : (
        <>
          <Link
            href={loginHref(loginNext)}
            className={`${styles.navLink} ${pathname === "/login" || pathname.startsWith("/login") ? styles.navLinkActive : ""}`}
          >
            Вход
          </Link>
          <NavLink href="/register" pathname={pathname}>
            Регистрация
          </NavLink>
        </>
      )}
    </>
  );

  const logoutControl = user ? (
    <button type="button" className={styles.navButton} onClick={onLogout}>
      Выйти
    </button>
  ) : null;

  return (
    <header className={`${styles.header} ${hideBottomNav ? styles.headerCompact : ""}`}>
      <div className={styles.brandRow}>
        <Link href="/" className={styles.brand}>
          <WaveMark className={styles.mark} decorative />
          <span>MyWave Event</span>
        </Link>
        {subtitle ? <p className={styles.subtitle}>{subtitle}</p> : null}
        {user && !hideBottomNav ? (
          <p className={styles.session}>
            {user.display_name || user.email}
            {roleLabel ? ` · ${roleLabel}` : ""}
          </p>
        ) : user && hideBottomNav && roleLabel ? (
          <p className={styles.session}>{roleLabel}</p>
        ) : null}
      </div>
      {hideBottomNav ? null : (
        <nav className={`${styles.nav} ${styles.desktopNav}`} aria-label="Основная навигация">
          {primaryLinks}
          {logoutControl}
        </nav>
      )}
      {hideBottomNav ? null : (
        <nav className={styles.bottomNav} aria-label="Мобильная навигация">
          {primaryLinks}
        </nav>
      )}
    </header>
  );
}

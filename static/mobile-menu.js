(() => {
    const toggle = document.querySelector("#mobile-menu-toggle");
    const backdrop = document.querySelector("#mobile-menu-backdrop");
    const menu = document.querySelector("#mobile-account-menu");
    const closeButton = document.querySelector("#mobile-menu-close");
    const themeAction = document.querySelector("#mobile-theme-action");
    const themeToggle = document.querySelector("#theme-toggle");
    const bottomNav = document.querySelector(".bottom-nav");

    if (!toggle || !backdrop || !menu || !closeButton) {
        return;
    }

    const mobileViewport = window.matchMedia("(max-width: 680px)");
    let lastScrollY = window.scrollY;
    let scrollUpdatePending = false;

    const updateBottomNav = () => {
        scrollUpdatePending = false;
        const currentScrollY = window.scrollY;

        if (!bottomNav) {
            lastScrollY = currentScrollY;
            return;
        }

        if (!mobileViewport.matches || !backdrop.hidden ||
                currentScrollY <= 0 || currentScrollY < lastScrollY) {
            bottomNav.classList.remove("is-hidden");
        } else if (currentScrollY > lastScrollY) {
            bottomNav.classList.add("is-hidden");
        }
        lastScrollY = currentScrollY;
    };

    if (bottomNav) {
        window.addEventListener("scroll", () => {
            if (scrollUpdatePending) {
                return;
            }
            scrollUpdatePending = true;
            window.requestAnimationFrame(updateBottomNav);
        }, { passive: true });

        window.addEventListener("resize", () => {
            lastScrollY = window.scrollY;
            if (!mobileViewport.matches) {
                bottomNav.classList.remove("is-hidden");
            }
        });
    }

    const closeMenu = (restoreFocus = true) => {
        backdrop.hidden = true;
        menu.setAttribute("aria-hidden", "true");
        toggle.setAttribute("aria-expanded", "false");
        toggle.setAttribute("aria-label", "Open account menu");
        document.body.classList.remove("mobile-menu-open");
        if (restoreFocus) {
            toggle.focus();
        }
    };

    const openMenu = () => {
        backdrop.hidden = false;
        bottomNav?.classList.remove("is-hidden");
        menu.setAttribute("aria-hidden", "false");
        toggle.setAttribute("aria-expanded", "true");
        toggle.setAttribute("aria-label", "Close account menu");
        document.body.classList.add("mobile-menu-open");
        closeButton.focus();
    };

    toggle.addEventListener("click", () => {
        if (backdrop.hidden) {
            openMenu();
        } else {
            closeMenu();
        }
    });

    closeButton.addEventListener("click", () => closeMenu());
    backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) {
            closeMenu();
        }
    });
    menu.addEventListener("click", (event) => {
        if (event.target.closest("a")) {
            closeMenu(false);
        }
    });
    themeAction?.addEventListener("click", () => {
        closeMenu(false);
        themeToggle?.click();
    });

    document.addEventListener("keydown", (event) => {
        if (backdrop.hidden) {
            return;
        }
        if (event.key === "Escape") {
            closeMenu();
            return;
        }
        if (event.key !== "Tab") {
            return;
        }

        const focusable = menu.querySelectorAll("a, button");
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    });
})();

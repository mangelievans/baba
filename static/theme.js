(() => {
    const root = document.documentElement;
    const button = document.querySelector("#theme-toggle");
    const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
    const modes = ["system", "light", "dark"];
    const labels = {
        system: "System",
        light: "Light",
        dark: "Dark"
    };
    let mode = root.dataset.themeMode || "system";

    const applyMode = (nextMode, persist = false) => {
        mode = modes.includes(nextMode) ? nextMode : "system";
        root.dataset.themeMode = mode;
        root.dataset.theme = mode === "system"
            ? (systemTheme.matches ? "dark" : "light")
            : mode;

        if (button) {
            button.dataset.themeMode = mode;
            button.querySelector(".theme-toggle-label").textContent = labels[mode];
            button.setAttribute("aria-label", `Theme: ${labels[mode]}. Click to change.`);
            button.title = `Theme: ${labels[mode]}. Click to change.`;
        }

        if (persist) {
            try {
                localStorage.setItem("sociallink-theme", mode);
            } catch (error) {
                console.error("Could not save the theme preference.", error);
            }
        }
    };

    applyMode(mode);

    if (button) {
        button.addEventListener("click", () => {
            const nextIndex = (modes.indexOf(mode) + 1) % modes.length;
            applyMode(modes[nextIndex], true);
        });
    }

    systemTheme.addEventListener("change", () => {
        if (mode === "system") {
            applyMode("system");
        }
    });
})();

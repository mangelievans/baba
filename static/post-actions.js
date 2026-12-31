(() => {
    document.addEventListener("submit", async (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement) || !form.matches(".social-action-form[data-social-action]")) {
            return;
        }

        event.preventDefault();
        const postCard = form.closest(".post-card");
        const submitButton = form.querySelector("button[type='submit']");
        const error = form.querySelector(".social-action-error");
        if (!postCard || !submitButton || !error || submitButton.disabled) {
            return;
        }

        error.hidden = true;
        error.textContent = "";
        submitButton.disabled = true;
        form.setAttribute("aria-busy", "true");

        try {
            const response = await fetch(form.action, {
                method: form.method,
                headers: { Accept: "application/json" },
                body: new FormData(form),
                credentials: "same-origin"
            });
            if (!(response.headers.get("content-type") || "").includes("application/json")) {
                throw new Error("The server returned an invalid response. Please try again.");
            }

            const state = await response.json();
            if (response.status === 401 && state.login_url) {
                window.location.assign(state.login_url);
                return;
            }
            if (!response.ok) {
                throw new Error(state.error || "Could not update this post. Please try again.");
            }

            for (const actionForm of postCard.querySelectorAll(".social-action-form[data-social-action]")) {
                const action = actionForm.dataset.socialAction;
                const isLike = action === "like";
                const active = state[isLike ? "user_has_liked" : "user_has_reposted"];
                const count = state[isLike ? "like_count" : "repost_count"];
                const button = actionForm.querySelector("button[type='submit']");
                const countLabel = button && button.querySelector("span");
                if (!button || !countLabel) {
                    throw new Error("Could not update the post controls. Please reload the page.");
                }

                countLabel.textContent = count;
                button.setAttribute("aria-label", `${active
                    ? (isLike ? "Unlike" : "Unrepost")
                    : (isLike ? "Like" : "Repost")} (${count})`);
                button.setAttribute("aria-pressed", String(active));
                button.classList.toggle("is-active", active);
            }
        } catch (actionError) {
            console.error("Could not update post action.", actionError);
            error.textContent = actionError.message || "Could not update this post. Please try again.";
            error.hidden = false;
        } finally {
            submitButton.disabled = false;
            form.removeAttribute("aria-busy");
        }
    });
})();

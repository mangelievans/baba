(() => {
    const quoteScrollKey = "babafy-quote-scroll";

    try {
        const savedPosition = JSON.parse(
            sessionStorage.getItem(quoteScrollKey) || "null"
        );
        if (savedPosition && Date.now() - savedPosition.savedAt < 10 * 60 * 1000 &&
                savedPosition.url === window.location.href) {
            window.requestAnimationFrame(() => {
                const anchor = savedPosition.anchorId
                    ? document.getElementById(savedPosition.anchorId)
                    : null;
                if (anchor && Number.isFinite(savedPosition.anchorTop)) {
                    const offset = anchor.getBoundingClientRect().top -
                        savedPosition.anchorTop;
                    window.scrollTo(0, Math.max(0, window.scrollY + offset));
                } else {
                    window.scrollTo(0, savedPosition.scrollY);
                }
                sessionStorage.removeItem(quoteScrollKey);
            });
        } else if (savedPosition &&
                Date.now() - savedPosition.savedAt >= 10 * 60 * 1000) {
            sessionStorage.removeItem(quoteScrollKey);
        }
    } catch (error) {
        console.error("Could not restore the quote return position.", error);
    }

    document.addEventListener("click", (event) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey ||
                event.shiftKey || event.altKey) {
            return;
        }
        const target = event.target instanceof Element ? event.target : null;
        const quoteLink = target ? target.closest("a.quote-action-button") : null;
        if (!quoteLink) {
            return;
        }
        try {
            const postCard = quoteLink.closest(".post-card");
            sessionStorage.setItem(quoteScrollKey, JSON.stringify({
                url: window.location.href,
                scrollY: window.scrollY,
                anchorId: postCard?.id || null,
                anchorTop: postCard?.getBoundingClientRect().top ?? null,
                savedAt: Date.now()
            }));
        } catch (error) {
            console.error("Could not save the quote return position.", error);
        }
    });

    const appendReply = (form, reply) => {
        const replySection = form.closest(".post-replies");
        if (!replySection || replySection.querySelector(
            `[data-reply-id="${reply.id}"]`
        )) {
            return;
        }

        const avatarPath = (reply.profile_photo_path || "uploads/avatars/image.png")
            .replace(/\\/g, "/");
        const avatarName = avatarPath.split("/").pop();
        const avatarUrl = form.dataset.avatarUrlTemplate
            .replace("__avatar__", encodeURIComponent(avatarName));
        const profileUrl = form.dataset.profileUrlTemplate
            .replace("__username__", encodeURIComponent(reply.username));
        const item = document.createElement("article");
        item.className = "reply-item";
        item.dataset.replyId = reply.id;

        const avatar = document.createElement("img");
        avatar.className = "reply-avatar";
        avatar.src = new URL(avatarUrl, window.location.origin).href;
        avatar.alt = "";

        const body = document.createElement("div");
        body.className = "reply-body";
        const header = document.createElement("header");
        header.className = "reply-header";
        const authorLine = document.createElement("span");
        authorLine.className = "post-author-line";
        const author = document.createElement("a");
        author.href = new URL(profileUrl, window.location.origin).href;
        author.textContent = `@${reply.username}`;
        authorLine.append(author);

        if (reply.is_verified) {
            const badge = document.createElementNS("http://www.w3.org/2000/svg", "svg");
            badge.setAttribute("class", "verification-badge");
            badge.setAttribute("viewBox", "0 0 24 24");
            badge.setAttribute("role", "img");
            badge.setAttribute("aria-label", "Verified account");
            badge.setAttribute("title", "Verified account");
            const shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
            shape.setAttribute("fill", "currentColor");
            shape.setAttribute(
                "d",
                "M12 1.25 14.28 2.65 16.93 2.5 18.2 4.83 20.65 5.85 20.48 8.5 21.9 10.78 20.5 13.06 20.65 15.71 18.2 16.73 16.93 19.06 14.28 18.91 12 20.31 9.72 18.91 7.07 19.06 5.8 16.73 3.35 15.71 3.52 13.06 2.1 10.78 3.52 8.5 3.35 5.85 5.8 4.83 7.07 2.5 9.72 2.65Z"
            );
            const check = document.createElementNS("http://www.w3.org/2000/svg", "path");
            check.setAttribute("d", "m7.5 11.9 3 3 6-6.2");
            check.setAttribute("fill", "none");
            check.setAttribute("stroke", "#fff");
            check.setAttribute("stroke-width", "2.2");
            check.setAttribute("stroke-linecap", "round");
            check.setAttribute("stroke-linejoin", "round");
            badge.append(shape, check);
            authorLine.append(badge);
        }

        const time = document.createElement("time");
        time.textContent = reply.created_at;
        header.append(authorLine, time);
        const content = document.createElement("p");
        content.className = "reply-content";
        content.textContent = reply.content;
        body.append(header, content);
        item.append(avatar, body);
        form.insertAdjacentElement("beforebegin", item);
    };

    document.addEventListener("submit", async (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) {
            return;
        }

        if (form.matches(".reply-form")) {
            event.preventDefault();
            const button = form.querySelector("button[type='submit']");
            const input = form.querySelector("input[name='content']");
            const section = form.closest(".post-replies");
            const error = section && section.querySelector(".reply-form-error");
            if (!button || !input || !section || !error || button.disabled) {
                return;
            }

            error.hidden = true;
            button.disabled = true;
            form.setAttribute("aria-busy", "true");
            const scrollY = window.scrollY;
            try {
                const response = await fetch(form.action, {
                    method: form.method,
                    headers: { Accept: "application/json" },
                    body: new FormData(form),
                    credentials: "same-origin"
                });
                const result = await response.json();
                if (response.status === 401 && result.login_url) {
                    window.location.assign(result.login_url);
                    return;
                }
                if (!response.ok) {
                    throw new Error(result.error || "Could not send your reply.");
                }

                appendReply(form, result.reply);
                section.querySelector(".replies-heading").textContent =
                    `Replies (${result.reply_count})`;
                input.value = "";
                window.scrollTo(0, scrollY);
            } catch (replyError) {
                console.error("Could not submit reply.", replyError);
                error.textContent = replyError.message || "Could not send your reply.";
                error.hidden = false;
            } finally {
                button.disabled = false;
                form.removeAttribute("aria-busy");
            }
            return;
        }

        if (!form.matches(".social-action-form[data-social-action]")) {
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

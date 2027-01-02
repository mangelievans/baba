(() => {
    const widget = document.querySelector(".notification-widget");
    const trigger = document.querySelector("#notification-trigger");
    const panel = document.querySelector("#notification-panel");
    const badge = document.querySelector("#notification-badge");
    const list = document.querySelector("#notification-list");
    const markAll = document.querySelector("#notification-read-all");
    const error = document.querySelector("#notification-error");
    const messageBadge = document.querySelector("#message-badge");
    const messageLink = messageBadge?.closest(".bottom-nav-link");

    if (!widget || !trigger || !panel || !badge || !list || !markAll) {
        return;
    }

    let unreadCount = Number(badge.textContent) || 0;
    let unreadMessageCount = Number(messageBadge?.textContent) || 0;
    let latestNotificationId = Number(widget.dataset.latestId) || 0;
    let pollTimer = null;
    let pollInProgress = false;
    let stopped = false;
    let pollFailed = false;

    const updateCount = () => {
        document.querySelectorAll(
            "#notification-badge, [data-notification-badge]"
        ).forEach((countBadge) => {
            countBadge.textContent = unreadCount > 99 ? "99+" : String(unreadCount);
            countBadge.hidden = unreadCount === 0;
        });
        markAll.disabled = unreadCount === 0;
        trigger.setAttribute("aria-label", `Notifications, ${unreadCount} unread`);
    };

    const updateMessageCount = () => {
        if (!messageBadge) {
            return;
        }
        messageBadge.textContent = unreadMessageCount > 99
            ? "99+"
            : String(unreadMessageCount);
        messageBadge.hidden = unreadMessageCount === 0;
        messageLink?.setAttribute(
            "aria-label",
            unreadMessageCount
                ? `Messages, ${unreadMessageCount} unread`
                : "Messages"
        );
    };

    const addNotification = (notification) => {
        if (list.querySelector(`[data-notification-id="${notification.id}"]`)) {
            return;
        }
        const empty = document.querySelector("#notification-empty");
        if (empty) {
            empty.remove();
        }

        const item = document.createElement("li");
        item.className = "notification-item is-unread";
        item.dataset.notificationId = notification.id;
        const link = document.createElement("a");
        link.href = new URL(notification.url, window.location.origin).href;
        const avatar = document.createElement("img");
        avatar.alt = "";
        const avatarPath = (notification.actor_avatar || "uploads/avatars/image.png")
            .replace(/\\/g, "/");
        const avatarName = avatarPath.split("/").pop();
        const avatarUrl = widget.dataset.avatarUrlTemplate
            .replace("__avatar__", encodeURIComponent(avatarName));
        avatar.src = new URL(avatarUrl, window.location.origin).href;
        const content = document.createElement("span");
        const text = document.createElement("strong");
        text.textContent = notification.text;
        const time = document.createElement("time");
        time.textContent = notification.created_at;
        content.append(text, time);
        link.append(avatar, content);
        item.append(link);
        list.prepend(item);

        while (list.children.length > 10) {
            list.lastElementChild.remove();
        }

        unreadCount += 1;
        updateCount();
        if (notification.kind === "message") {
            unreadMessageCount += 1;
            updateMessageCount();
        }
    };

    updateCount();
    updateMessageCount();
    trigger.addEventListener("click", () => {
        const isOpen = !panel.hidden;
        panel.hidden = isOpen;
        trigger.setAttribute("aria-expanded", String(!isOpen));
    });

    document.addEventListener("click", (event) => {
        if (!widget.contains(event.target) && !panel.hidden) {
            panel.hidden = true;
            trigger.setAttribute("aria-expanded", "false");
        }
    });

    markAll.addEventListener("click", async () => {
        markAll.disabled = true;
        if (error) {
            error.hidden = true;
        }
        try {
            const response = await fetch(widget.dataset.readAllUrl, { method: "POST" });
            const result = await response.json();
            if (!response.ok) {
                throw new Error(result.error || "Could not update notifications.");
            }
            unreadCount = result.unread_count;
            unreadMessageCount = Number(result.unread_message_count) || 0;
            list.querySelectorAll(".notification-item").forEach((item) => {
                item.classList.remove("is-unread");
            });
            updateCount();
            updateMessageCount();
        } catch (readError) {
            if (error) {
                error.textContent = readError.message || "Could not update notifications.";
                error.hidden = false;
            }
            markAll.disabled = false;
        }
    });

    const schedulePoll = (delay = 15000) => {
        if (stopped) {
            return;
        }
        window.clearTimeout(pollTimer);
        pollTimer = window.setTimeout(pollNotifications, delay);
    };

    const pollNotifications = async () => {
        if (stopped) {
            return;
        }
        if (document.hidden) {
            schedulePoll();
            return;
        }
        if (pollInProgress) {
            schedulePoll(1000);
            return;
        }

        pollInProgress = true;
        try {
            const updatesUrl = new URL(widget.dataset.eventsUrl, window.location.origin);
            updatesUrl.searchParams.set("after", String(latestNotificationId));
            const response = await fetch(updatesUrl, {
                headers: { Accept: "application/json" },
                cache: "no-store"
            });
            const result = await response.json();
            if (!response.ok) {
                throw new Error(result.error || "Notifications could not be refreshed.");
            }
            for (const notification of result.notifications) {
                addNotification(notification);
                latestNotificationId = Math.max(
                    latestNotificationId,
                    Number(notification.id)
                );
            }
            unreadCount = Number(result.unread_count) || 0;
            unreadMessageCount = Number(result.unread_message_count) || 0;
            updateCount();
            updateMessageCount();
            if (error) {
                error.hidden = true;
            }
            pollFailed = false;
        } catch (pollError) {
            if (error) {
                error.textContent = pollError.message
                    || "Notifications could not be refreshed. Try again later.";
                error.hidden = false;
            }
            if (!pollFailed) {
                console.error("Could not refresh notifications.", pollError);
            }
            pollFailed = true;
        } finally {
            pollInProgress = false;
            schedulePoll();
        }
    };

    document.addEventListener("visibilitychange", () => {
        if (!document.hidden) {
            schedulePoll(0);
        }
    });
    window.addEventListener("pagehide", () => {
        stopped = true;
        window.clearTimeout(pollTimer);
    });
    pollNotifications();
})();

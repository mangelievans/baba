(() => {
    const widget = document.querySelector(".notification-widget");
    const trigger = document.querySelector("#notification-trigger");
    const panel = document.querySelector("#notification-panel");
    const badge = document.querySelector("#notification-badge");
    const list = document.querySelector("#notification-list");
    const markAll = document.querySelector("#notification-read-all");
    const error = document.querySelector("#notification-error");

    if (!widget || !trigger || !panel || !badge || !list || !markAll) {
        return;
    }

    let unreadCount = Number(badge.textContent) || 0;

    const updateCount = () => {
        document.querySelectorAll(".notification-badge").forEach((countBadge) => {
            countBadge.textContent = unreadCount > 99 ? "99+" : String(unreadCount);
            countBadge.hidden = unreadCount === 0;
        });
        markAll.disabled = unreadCount === 0;
        trigger.setAttribute("aria-label", `Notifications, ${unreadCount} unread`);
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
    };

    updateCount();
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
            list.querySelectorAll(".notification-item").forEach((item) => {
                item.classList.remove("is-unread");
            });
            updateCount();
        } catch (readError) {
            if (error) {
                error.textContent = readError.message || "Could not update notifications.";
                error.hidden = false;
            }
            markAll.disabled = false;
        }
    });

    if ("EventSource" in window) {
        const events = new EventSource(widget.dataset.eventsUrl);
        events.addEventListener("notification", (event) => {
            try {
                addNotification(JSON.parse(event.data));
            } catch (parseError) {
                console.error("Could not read incoming notification.", parseError);
            }
        });
    }
})();

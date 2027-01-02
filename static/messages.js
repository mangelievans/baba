(() => {
    const thread = document.querySelector(".message-thread");
    const form = document.querySelector("#message-form");
    const input = document.querySelector("#message-content");
    const list = document.querySelector("#message-list");
    const status = document.querySelector(".message-live-status");
    const error = document.querySelector("#message-error");

    if (!thread || !form || !input || !list || !status || !error) {
        return;
    }

    const appendMessage = (message) => {
        if (list.querySelector(`[data-message-id="${message.id}"]`)) {
            return;
        }

        const wasNearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 80;
        const item = document.createElement("li");
        item.className = message.sender_id === Number(thread.dataset.currentUserId)
            ? "message-item message-own"
            : "message-item message-incoming";
        item.dataset.messageId = message.id;

        if (message.sender_id !== Number(thread.dataset.currentUserId)) {
            const avatar = document.createElement("img");
            avatar.className = "message-avatar";
            avatar.alt = "";
            const avatarPath = (message.sender_avatar || "uploads/avatars/image.png")
                .replace(/\\/g, "/");
            const avatarName = avatarPath.split("/").pop();
            const avatarUrl = thread.dataset.avatarUrlTemplate
                .replace("__avatar__", encodeURIComponent(avatarName));
            avatar.src = new URL(avatarUrl, window.location.origin).href;
            item.append(avatar);
        }

        const bubble = document.createElement("div");
        bubble.className = "message-bubble";
        const content = document.createElement("p");
        content.textContent = message.content;
        const time = document.createElement("time");
        time.textContent = message.created_at;
        bubble.append(content, time);
        item.append(bubble);
        list.append(item);
        error.hidden = true;

        if (wasNearBottom) {
            list.scrollTop = list.scrollHeight;
        }
    };

    list.scrollTop = list.scrollHeight;
    let latestMessageId = Number(thread.dataset.latestMessageId) || 0;
    let pollTimer = null;
    let pollInProgress = false;
    let stopped = false;
    let pollFailed = false;

    const schedulePoll = (delay = 5000) => {
        if (stopped) {
            return;
        }
        window.clearTimeout(pollTimer);
        pollTimer = window.setTimeout(pollMessages, delay);
    };

    const pollMessages = async () => {
        if (stopped) {
            return;
        }
        if (document.hidden) {
            schedulePoll(15000);
            return;
        }
        if (pollInProgress) {
            schedulePoll(1000);
            return;
        }

        pollInProgress = true;
        try {
            const updatesUrl = new URL(thread.dataset.eventsUrl, window.location.origin);
            updatesUrl.searchParams.set("after", String(latestMessageId));
            const response = await fetch(updatesUrl, {
                headers: { Accept: "application/json" },
                cache: "no-store"
            });
            const result = await response.json();
            if (!response.ok) {
                throw new Error(result.error || "Messages could not be refreshed.");
            }
            for (const message of result.messages) {
                appendMessage(message);
                latestMessageId = Math.max(latestMessageId, Number(message.id));
            }
            status.textContent = "Live";
            pollFailed = false;
        } catch (pollError) {
            status.textContent = "Reconnecting to live messages…";
            if (!pollFailed) {
                console.error("Could not refresh messages.", pollError);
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
    pollMessages();

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        error.hidden = true;
        const button = form.querySelector("button[type='submit']");
        button.disabled = true;
        try {
            const response = await fetch(thread.dataset.sendUrl, {
                method: "POST",
                headers: { "Content-Type": "application/x-www-form-urlencoded" },
                body: new URLSearchParams(new FormData(form))
            });
            const result = await response.json();
            if (!response.ok) {
                throw new Error(result.error || "Message could not be sent.");
            }
            appendMessage(result);
            input.value = "";
            input.focus();
        } catch (sendError) {
            error.textContent = sendError.message || "Message could not be sent. Try again.";
            error.hidden = false;
        } finally {
            button.disabled = false;
        }
    });
})();

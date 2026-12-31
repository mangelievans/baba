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
    if ("EventSource" in window) {
        const events = new EventSource(thread.dataset.eventsUrl);
        events.addEventListener("open", () => {
            status.textContent = "Live";
        });
        events.addEventListener("message", (event) => {
            try {
                appendMessage(JSON.parse(event.data));
            } catch (parseError) {
                console.error("Could not read incoming message.", parseError);
                status.textContent = "A message could not be displayed.";
            }
        });
        events.addEventListener("error", () => {
            status.textContent = "Reconnecting to live messages…";
        });
    } else {
        status.textContent = "Live messaging is not supported by this browser.";
    }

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

document.querySelectorAll(".flash-stack").forEach((flashStack) => {
    window.setTimeout(() => flashStack.remove(), 5000);
});

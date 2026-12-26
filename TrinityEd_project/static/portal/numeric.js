// Let the surrounding window scroll without stepping a focused number input.
document.addEventListener("wheel", event => {
  if (event.target instanceof HTMLInputElement && event.target.type === "number" &&
      event.target === document.activeElement) event.target.blur();
}, {capture: true, passive: true});

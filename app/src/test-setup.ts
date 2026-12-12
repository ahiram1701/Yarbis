import "@testing-library/jest-dom/vitest";

// jsdom no implementa scrollIntoView.
Element.prototype.scrollIntoView = function scrollIntoView() {};

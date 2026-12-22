/**
 * Language boot script for the root layout (a server component). Kept out of
 * lib/i18n.ts because that is a client module, and a server component should
 * import only components from it.
 */
export const LANG_KEY = "mm_lang";

/** Inline in <head>: sets lang/dir before first paint from the last language used here. */
export const LANG_BOOT_SCRIPT = `(function(){try{var l=localStorage.getItem("${LANG_KEY}");if(l&&/^(en|hi|ur|es)$/.test(l)){document.documentElement.lang=l;document.documentElement.dir=l==="ur"?"rtl":"ltr";}}catch(e){}})();`;

/** An address inside the site, whatever folder it is published under. */
export const at = (path: string) => `${import.meta.env.BASE_URL.replace(/\/$/, "")}/${path}`;

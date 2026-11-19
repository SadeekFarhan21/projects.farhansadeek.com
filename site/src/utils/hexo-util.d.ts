declare module "hexo-util" {
  export function slugize(str: string, options?: { separator?: string; transform?: number }): string;
  export function highlight(code: string, options?: Record<string, unknown>): string;
  export function isExternalLink(input: string, sitehost: string, exclude?: string[]): boolean;
}

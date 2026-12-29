export declare const SCHEMAS: string[];
export declare const outputFolder: URL;
export declare function generate(): Promise<Record<string, string>>;
export function prepare(name: string, schema: Record<string, unknown>): Record<string, unknown>;

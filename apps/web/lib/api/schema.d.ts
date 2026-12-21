export interface components {
    schemas: {
        GameEntity: {
            /** Format: uuid */
            id: string;
            product: string;
            type: string;
            /** Format: int64 */
            externalId: number;
            slug: string;
            /** @enum {string} */
            locale: "en_US" | "ru_RU";
            /**
             * @description Locale that actually supplied the canonical displayed name.
             * @enum {string}
             */
            resolvedLocale: "en_US" | "ru_RU";
            /** @description True when the requested locale was unavailable and the English source value was returned. */
            localeFallback: boolean;
            name: string;
            description: string;
            /** @description Exact source-backed description before DB2 token resolution. */
            rawDescription: string;
            /** @description Display-ready description after resolving build-pinned DB2 value tokens. */
            resolvedDescription: string;
            /** @description Raw, build-pinned source payload for the published entity version. */
            payload: {
                [key: string]: unknown;
            };
            /** @description Source-backed English and Russian fields. No synthetic translations are added. */
            localizations: {
                [key: string]: components["schemas"]["GameEntityLocalization"];
            };
            tooltip?: components["schemas"]["GameTooltip"];
            /** @description Source-backed media for the published entity build. Empty or absent when no publishable media exists. */
            media?: components["schemas"]["GameEntityMedia"][];
            iconName?: string;
            /** Format: uri */
            iconUrl?: string;
            quality?: number;
            /** Format: int64 */
            buildId?: number;
            /** Format: date-time */
            updatedAt: string;
        };
        GameEntityHighlight: {
            key: string;
            value: string;
        };
        GameEntityLocalization: {
            /** @description Source-backed name in the requested locale. Empty means the source has no value. */
            name: string;
            /** @description Source-backed description in the requested locale. Empty means the source has no value. */
            description: string;
            /** @description Display-ready description after resolving build-pinned DB2 value tokens. Empty means no source value. */
            resolvedDescription: string;
        };
        GameEntityMedia: {
            /** @example icon */
            kind: string;
            /** @example icon */
            assetKey: string;
            /**
             * Format: uri
             * @description Cached URL when available, otherwise the verified remote asset URL.
             */
            url: string;
            /** @example blizzard_api */
            source: string;
            /** Format: uri */
            sourceUrl: string;
            /** @example en_US */
            locale: string;
            /** @example image/jpeg */
            mimeType: string;
            /** @enum {string} */
            cacheStatus: "remote" | "cached" | "blocked" | "failed";
            /** Format: int64 */
            fileDataId?: number;
            width?: number;
            height?: number;
            primary: boolean;
        };
        GameEntityRelationship: {
            /** @enum {string} */
            direction: "outgoing" | "incoming";
            relation: string;
            /** Format: int64 */
            buildId: number;
            attributes: {
                [key: string]: unknown;
            };
            entity: components["schemas"]["GameEntitySummary"];
        };
        GameEntitySummary: {
            /** Format: uuid */
            id: string;
            type: string;
            /** Format: int64 */
            externalId: number;
            slug: string;
            name: string;
            product?: string;
            /** @enum {string} */
            locale?: "en_US" | "ru_RU";
            localeFallback?: boolean;
            description?: string;
            iconName?: string;
            /** Format: uri */
            iconUrl?: string;
            quality?: number;
            itemLevel?: number;
            requiredLevel?: number;
            /** @description Source inventory slot code or label; absent when unknown. */
            inventoryType?: string;
            /** Format: int64 */
            buildId?: number;
            /** Format: date-time */
            updatedAt?: string;
            highlights?: components["schemas"]["GameEntityHighlight"][];
        };
        GameEntitySummaryPage: {
            data: components["schemas"]["GameEntitySummary"][];
            pagination: components["schemas"]["SummaryCursorPage"];
        };
        GameTooltip: {
            plainText: string;
            blocks: {
                [key: string]: unknown;
            }[];
        };
        SummaryCursorPage: {
            nextCursor?: string;
            hasMore: boolean;
            /** Format: int64 */
            total?: number;
        };
    };
}

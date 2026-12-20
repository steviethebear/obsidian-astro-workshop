import type { ImageMetadata } from 'astro';

const vaultAssets = import.meta.glob<{ default: ImageMetadata }>(
  '/src/content/_assets/*.{jpeg,jpg,png,webp,avif,gif,svg}',
  { eager: true }
);

const editorialAssets = import.meta.glob<{ default: ImageMetadata }>(
  '/src/assets/editorial/*.{jpeg,jpg,png,webp,avif,gif,svg}',
  { eager: true }
);

export function getVaultAssetImage(safeName: string | undefined): ImageMetadata | undefined {
  if (!safeName) return undefined;
  return vaultAssets[`/src/content/_assets/${safeName}`]?.default;
}

export function getEditorialImage(filename: string): ImageMetadata | undefined {
  return editorialAssets[`/src/assets/editorial/${filename}`]?.default;
}

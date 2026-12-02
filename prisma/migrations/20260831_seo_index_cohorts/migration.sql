-- Search Console evidence and a durable per-product manual override.
-- Metadata-only fields: applying this migration must not touch updatedAt or
-- contentUpdatedAt and therefore must not advance sitemap lastmod.
ALTER TABLE "Product"
  ADD COLUMN "seoClicks" INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN "seoImpressions" INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN "seoLastSeenAt" TIMESTAMP(3),
  ADD COLUMN "indexOverride" BOOLEAN,
  ADD COLUMN "sitemapEligible" BOOLEAN,
  ADD COLUMN "seoExperimentGroup" TEXT;

CREATE INDEX "Product_seoClicks_idx" ON "Product"("seoClicks");
CREATE INDEX "Product_seoImpressions_idx" ON "Product"("seoImpressions");
CREATE INDEX "Product_indexOverride_idx" ON "Product"("indexOverride");
CREATE INDEX "Product_sitemapEligible_id_idx" ON "Product"("sitemapEligible", "id");
CREATE INDEX "Product_seoExperimentGroup_idx" ON "Product"("seoExperimentGroup");

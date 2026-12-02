-- AlterTable
-- Product identity follows the URL's manufacturer + literal ordering code.
CREATE UNIQUE INDEX "Product_manufacturer_partNumber_key" ON "Product"("manufacturer", "partNumber");
CREATE INDEX "Product_partNumber_idx" ON "Product"("partNumber");
DROP INDEX "Product_partNumber_key";

ALTER TABLE "Product" ADD COLUMN     "catalogContent" JSONB,
ADD COLUMN     "catalogFamily" TEXT,
ADD COLUMN     "catalogState" TEXT NOT NULL DEFAULT 'active',
ADD COLUMN     "engineeringSample" BOOLEAN NOT NULL DEFAULT false,
ADD COLUMN     "lifecycle" TEXT,
ADD COLUMN     "lifecycleBasis" TEXT,
ADD COLUMN     "lifecycleConfidence" TEXT,
ADD COLUMN     "pdnReplacement" TEXT,
ADD COLUMN     "pnSyntax" TEXT,
ADD COLUMN     "productType" TEXT;

-- CreateTable
CREATE TABLE "CatalogBatch" (
    "id" TEXT NOT NULL,
    "digest" TEXT NOT NULL,
    "manifest" JSONB NOT NULL,
    "appliedAt" TIMESTAMP(3),
    "rolledBackAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "CatalogBatch_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CatalogStaging" (
    "batchId" TEXT NOT NULL,
    "kind" TEXT NOT NULL,
    "url" TEXT NOT NULL,
    "payload" JSONB NOT NULL,

    CONSTRAINT "CatalogStaging_pkey" PRIMARY KEY ("batchId","kind","url")
);

-- CreateTable
CREATE TABLE "CatalogRedirect" (
    "oldPath" TEXT NOT NULL,
    "newPath" TEXT NOT NULL,
    "code" INTEGER NOT NULL DEFAULT 301,
    "source" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "CatalogRedirect_pkey" PRIMARY KEY ("oldPath")
);

-- CreateTable
CREATE TABLE "CatalogChangeLog" (
    "id" SERIAL NOT NULL,
    "batchId" TEXT NOT NULL,
    "productId" INTEGER NOT NULL,
    "url" TEXT NOT NULL,
    "oldData" JSONB NOT NULL,
    "newData" JSONB NOT NULL,
    "appliedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "CatalogChangeLog_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CatalogProductUrl" (
    "url" TEXT NOT NULL,
    "productId" INTEGER NOT NULL,
    "source" TEXT NOT NULL,

    CONSTRAINT "CatalogProductUrl_pkey" PRIMARY KEY ("url")
);

-- CreateTable
CREATE TABLE "CatalogReview" (
    "url" TEXT NOT NULL,
    "batchId" TEXT NOT NULL,
    "payload" JSONB NOT NULL,
    "decision" TEXT,
    "decidedValue" JSONB,
    "decidedBy" TEXT,
    "decidedAt" TIMESTAMP(3),

    CONSTRAINT "CatalogReview_pkey" PRIMARY KEY ("url")
);

-- CreateIndex
CREATE INDEX "CatalogStaging_batchId_kind_idx" ON "CatalogStaging"("batchId", "kind");

-- CreateIndex
CREATE INDEX "CatalogRedirect_source_idx" ON "CatalogRedirect"("source");

-- CreateIndex
CREATE UNIQUE INDEX "CatalogChangeLog_batchId_productId_key" ON "CatalogChangeLog"("batchId", "productId");

-- CreateIndex
CREATE INDEX "CatalogProductUrl_productId_idx" ON "CatalogProductUrl"("productId");

-- CreateIndex
CREATE INDEX "CatalogReview_batchId_decision_idx" ON "CatalogReview"("batchId", "decision");

-- CreateIndex

-- CreateIndex

-- CreateIndex

-- CreateIndex

-- CreateIndex

-- CreateIndex
CREATE INDEX "Product_catalogState_manufacturer_partNumber_idx" ON "Product"("catalogState", "manufacturer", "partNumber");


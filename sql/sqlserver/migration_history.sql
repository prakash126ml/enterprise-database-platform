IF OBJECT_ID(N'dbo.schema_migrations',N'U') IS NULL
CREATE TABLE dbo.schema_migrations (
    version_id NVARCHAR(100) NOT NULL PRIMARY KEY,
    checksum CHAR(64) NOT NULL,
    installed_at DATETIME2(6) NOT NULL DEFAULT SYSUTCDATETIME(),
    install_mode NVARCHAR(20) NOT NULL CHECK (install_mode IN ('applied','adopted'))
);

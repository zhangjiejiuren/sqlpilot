-- 建库 + 建账号
-- 需要 root 执行：mysql -u root -p < 00_databases.sql

CREATE DATABASE IF NOT EXISTS sqlpilot_business
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE DATABASE IF NOT EXISTS sqlpilot_meta
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

-- 业务库只读账号：执行器用它，数据库层就写不进去
CREATE USER IF NOT EXISTS 'sqlpilot_ro'@'%' IDENTIFIED BY 'SqlPilot_ro_2026';
GRANT SELECT ON sqlpilot_business.* TO 'sqlpilot_ro'@'%';

-- 应用账号：只读写元数据库，碰不到业务库
CREATE USER IF NOT EXISTS 'sqlpilot_app'@'%' IDENTIFIED BY 'SqlPilot_app_2026';
GRANT SELECT, INSERT, UPDATE, DELETE ON sqlpilot_meta.* TO 'sqlpilot_app'@'%';

FLUSH PRIVILEGES;

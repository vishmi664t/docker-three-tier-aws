-- InfraWatch schema (works on MySQL 5.7, 8.0, 8.4 and MariaDB)
--
-- Load it from the app-tier VM:
--   mysql -h <server>.mysql.database.azure.com -u <admin> -p --ssl-mode=REQUIRED < schema.sql

CREATE DATABASE IF NOT EXISTS infrawatch CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE infrawatch;

-- One row per server that runs the collector (every app-tier VM registers itself)
CREATE TABLE IF NOT EXISTS hosts (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  hostname      VARCHAR(100) NOT NULL,
  private_ip    VARCHAR(45),
  zone          VARCHAR(20),
  location      VARCHAR(40),
  vm_size       VARCHAR(40),
  os_info       VARCHAR(120),
  cpu_count     INT,
  mem_total_mb  INT,
  top_procs     TEXT,
  first_seen    DATETIME NOT NULL,
  last_seen     DATETIME NOT NULL,
  UNIQUE KEY uq_hostname (hostname)
) ENGINE=InnoDB;

-- One row every collection cycle (default 15s) per host. All times are UTC.
CREATE TABLE IF NOT EXISTS metrics (
  id              BIGINT AUTO_INCREMENT PRIMARY KEY,
  host_id         INT NOT NULL,
  collected_at    DATETIME NOT NULL,
  cpu_percent     FLOAT,
  mem_percent     FLOAT,
  disk_percent    FLOAT,
  load_1          FLOAT,
  process_count   INT,
  uptime_seconds  BIGINT,
  INDEX idx_host_time (host_id, collected_at),
  CONSTRAINT fk_metrics_host FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS alert_rules (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  name       VARCHAR(100) NOT NULL,
  metric     ENUM('cpu_percent','mem_percent','disk_percent','load_1') NOT NULL,
  operator   ENUM('>','<') NOT NULL DEFAULT '>',
  threshold  FLOAT NOT NULL,
  severity   ENUM('info','warning','critical') NOT NULL DEFAULT 'warning',
  enabled    TINYINT(1) NOT NULL DEFAULT 1,
  UNIQUE KEY uq_rule_name (name)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS alerts (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  host_id       INT NOT NULL,
  rule_id       INT NULL,
  severity      ENUM('info','warning','critical') NOT NULL,
  message       VARCHAR(255) NOT NULL,
  metric_value  FLOAT,
  triggered_at  DATETIME NOT NULL,
  acknowledged  TINYINT(1) NOT NULL DEFAULT 0,
  INDEX idx_alert_time (triggered_at),
  INDEX idx_alert_open (acknowledged, triggered_at),
  CONSTRAINT fk_alert_host FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE CASCADE,
  CONSTRAINT fk_alert_rule FOREIGN KEY (rule_id) REFERENCES alert_rules(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Starter alert rules (safe to re-run)
INSERT IGNORE INTO alert_rules (name, metric, operator, threshold, severity) VALUES
  ('High CPU',           'cpu_percent',  '>', 80, 'warning'),
  ('Critical CPU',       'cpu_percent',  '>', 95, 'critical'),
  ('High memory',        'mem_percent',  '>', 85, 'warning'),
  ('Disk filling up',    'disk_percent', '>', 80, 'warning'),
  ('Heavy load average', 'load_1',       '>', 3,  'info');

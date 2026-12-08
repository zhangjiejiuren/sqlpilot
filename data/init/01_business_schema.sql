-- 业务库：演示用电商数据
USE sqlpilot_business;

DROP TABLE IF EXISTS refunds;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS users;

CREATE TABLE users (
  id            BIGINT       NOT NULL AUTO_INCREMENT,
  name          VARCHAR(64)  NOT NULL,
  city          VARCHAR(32)  NOT NULL,
  phone         VARCHAR(20)  NOT NULL,
  registered_at DATETIME     NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_phone (phone),
  KEY idx_registered_at (registered_at),
  KEY idx_city (city)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE products (
  id       BIGINT        NOT NULL AUTO_INCREMENT,
  name     VARCHAR(128)  NOT NULL,
  category VARCHAR(32)   NOT NULL,
  price    DECIMAL(10,2) NOT NULL,
  PRIMARY KEY (id),
  KEY idx_category (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE orders (
  id         BIGINT        NOT NULL AUTO_INCREMENT,
  user_id    BIGINT        NOT NULL,
  pay_time   DATETIME      NULL,
  status     VARCHAR(16)   NOT NULL,
  amount     DECIMAL(10,2) NOT NULL,
  city       VARCHAR(32)   NOT NULL,
  created_at DATETIME      NOT NULL,
  PRIMARY KEY (id),
  KEY idx_user (user_id),
  KEY idx_pay_time (pay_time),
  KEY idx_status (status),
  KEY idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE order_items (
  id         BIGINT        NOT NULL AUTO_INCREMENT,
  order_id   BIGINT        NOT NULL,
  product_id BIGINT        NOT NULL,
  quantity   INT           NOT NULL,
  unit_price DECIMAL(10,2) NOT NULL,
  PRIMARY KEY (id),
  KEY idx_order (order_id),
  KEY idx_product (product_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE refunds (
  id            BIGINT      NOT NULL AUTO_INCREMENT,
  order_item_id BIGINT      NOT NULL,
  refund_status VARCHAR(16) NOT NULL,
  refund_time   DATETIME    NULL,
  reason        VARCHAR(64) NULL,
  PRIMARY KEY (id),
  KEY idx_item (order_item_id),
  KEY idx_status (refund_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

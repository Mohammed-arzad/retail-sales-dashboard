-- Arzadzz database schema (PostgreSQL). Generated from backend/models.py.
-- The API creates these tables automatically at start-up; use this file for manual/DBA setup or review.

CREATE TABLE products (
	id SERIAL NOT NULL, 
	stock_code VARCHAR(30) NOT NULL, 
	description VARCHAR(255) NOT NULL, 
	category VARCHAR(60), 
	unit_price NUMERIC(12, 2) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_products_price_nonneg CHECK (unit_price >= 0)
);

CREATE INDEX ix_products_category ON products (category);
CREATE UNIQUE INDEX ix_products_stock_code ON products (stock_code);

CREATE TABLE roles (
	id SERIAL NOT NULL, 
	name VARCHAR(30) NOT NULL, 
	description VARCHAR(200), 
	PRIMARY KEY (id), 
	UNIQUE (name)
);


CREATE TABLE users (
	id SERIAL NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	full_name VARCHAR(100) NOT NULL, 
	hashed_password VARCHAR(100) NOT NULL, 
	role_id INTEGER NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	failed_login_attempts INTEGER NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE INDEX ix_users_role_id ON users (role_id);

CREATE TABLE customers (
	id SERIAL NOT NULL, 
	customer_code INTEGER, 
	user_id INTEGER, 
	name VARCHAR(100), 
	email VARCHAR(255), 
	country VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX ix_customers_customer_code ON customers (customer_code);

CREATE TABLE password_reset_tokens (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	UNIQUE (token_hash)
);

CREATE INDEX ix_password_reset_tokens_user_id ON password_reset_tokens (user_id);

CREATE TABLE user_sessions (
	id VARCHAR(36) NOT NULL, 
	user_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	user_agent VARCHAR(255), 
	ip_address VARCHAR(64), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);

CREATE TABLE orders (
	id SERIAL NOT NULL, 
	invoice_no VARCHAR(30) NOT NULL, 
	customer_id INTEGER, 
	order_date TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	country VARCHAR(80), 
	status VARCHAR(20) NOT NULL, 
	total_amount NUMERIC(14, 2) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_orders_status CHECK (status in ('Pending','Delivered','Cancelled','Returned')), 
	FOREIGN KEY(customer_id) REFERENCES customers (id) ON DELETE SET NULL
);

CREATE INDEX ix_orders_country ON orders (country);
CREATE INDEX ix_orders_customer_id ON orders (customer_id);
CREATE UNIQUE INDEX ix_orders_invoice_no ON orders (invoice_no);
CREATE INDEX ix_orders_order_date ON orders (order_date);
CREATE INDEX ix_orders_status ON orders (status);

CREATE TABLE payments (
	id SERIAL NOT NULL, 
	order_id INTEGER NOT NULL, 
	method VARCHAR(30) NOT NULL, 
	amount NUMERIC(14, 2) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	transaction_ref VARCHAR(80), 
	paid_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_payments_method CHECK (method in ('UPI','Credit/Debit Card','Cash on Delivery','Net Banking')), 
	CONSTRAINT ck_payments_status CHECK (status in ('Paid','Pending','Failed','Refunded')), 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE
);

CREATE INDEX ix_payments_method ON payments (method);
CREATE INDEX ix_payments_order_id ON payments (order_id);

CREATE TABLE sales_records (
	id BIGSERIAL NOT NULL, 
	order_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price NUMERIC(12, 2) NOT NULL, 
	amount NUMERIC(14, 2) NOT NULL, 
	sold_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_sales_qty_nonzero CHECK (quantity <> 0), 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE, 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT
);

CREATE INDEX ix_sales_records_order_id ON sales_records (order_id);
CREATE INDEX ix_sales_records_product_id ON sales_records (product_id);
CREATE INDEX ix_sales_records_sold_at ON sales_records (sold_at);
CREATE INDEX ix_sales_sold_at_product ON sales_records (sold_at, product_id);

USE DemoClassicAsp;
GO

IF OBJECT_ID('dbo.Users','U') IS NULL
BEGIN
CREATE TABLE dbo.Users
(
  UserId INT IDENTITY(1,1) PRIMARY KEY,
  UserName NVARCHAR(100) NOT NULL UNIQUE,
  DisplayName NVARCHAR(150) NOT NULL,
  PasswordHash NVARCHAR(255) NOT NULL,
  RoleName NVARCHAR(50) NOT NULL,
  Status CHAR(1) NOT NULL DEFAULT 'A'
);
END
GO

IF OBJECT_ID('dbo.Customers','U') IS NULL
BEGIN
CREATE TABLE dbo.Customers
(
  CustomerId INT IDENTITY(1,1) PRIMARY KEY,
  CustomerName NVARCHAR(150) NOT NULL,
  Email NVARCHAR(150) NULL,
  Phone NVARCHAR(30) NULL,
  AddressLine1 NVARCHAR(150) NULL,
  City NVARCHAR(100) NULL,
  PostalCode NVARCHAR(20) NULL,
  Status CHAR(1) NOT NULL DEFAULT 'A'
);
END
GO

IF OBJECT_ID('dbo.Products','U') IS NULL
BEGIN
CREATE TABLE dbo.Products
(
  ProductId INT IDENTITY(1,1) PRIMARY KEY,
  ProductName NVARCHAR(150) NOT NULL,
  Sku NVARCHAR(50) NOT NULL UNIQUE,
  Category NVARCHAR(100) NOT NULL,
  UnitPrice DECIMAL(18,2) NOT NULL,
  Status CHAR(1) NOT NULL DEFAULT 'A'
);
END
GO

IF OBJECT_ID('dbo.Orders','U') IS NULL
BEGIN
CREATE TABLE dbo.Orders
(
  OrderId INT IDENTITY(1,1) PRIMARY KEY,
  CustomerId INT NOT NULL,
  Quantity INT NOT NULL,
  UnitPrice DECIMAL(18,2) NOT NULL,
  Subtotal DECIMAL(18,2) NOT NULL,
  TaxAmount DECIMAL(18,2) NOT NULL,
  TotalAmount DECIMAL(18,2) NOT NULL,
  Status NVARCHAR(30) NOT NULL,
  OrderDate DATETIME NOT NULL DEFAULT GETDATE(),
  CONSTRAINT FK_Orders_Customers FOREIGN KEY(CustomerId) REFERENCES dbo.Customers(CustomerId)
);
END
GO

IF OBJECT_ID('dbo.Inventory','U') IS NULL
BEGIN
CREATE TABLE dbo.Inventory
(
  InventoryId INT IDENTITY(1,1) PRIMARY KEY,
  ProductId INT NOT NULL UNIQUE,
  AvailableQuantity INT NOT NULL CHECK(AvailableQuantity >= 0),
  ReservedQuantity INT NOT NULL CHECK(ReservedQuantity >= 0),
  ReorderPoint INT NOT NULL,
  CONSTRAINT FK_Inventory_Products FOREIGN KEY(ProductId) REFERENCES dbo.Products(ProductId)
);
END
GO

IF OBJECT_ID('dbo.Invoices','U') IS NULL
BEGIN
CREATE TABLE dbo.Invoices
(
  InvoiceId INT IDENTITY(1,1) PRIMARY KEY,
  InvoiceNumber NVARCHAR(50) NOT NULL UNIQUE,
  CustomerId INT NOT NULL,
  InvoiceDate DATETIME NOT NULL DEFAULT GETDATE(),
  Amount DECIMAL(18,2) NOT NULL,
  Status NVARCHAR(30) NOT NULL,
  CONSTRAINT FK_Invoices_Customers FOREIGN KEY(CustomerId) REFERENCES dbo.Customers(CustomerId)
);
END
GO

IF OBJECT_ID('dbo.SupportTickets','U') IS NULL
BEGIN
CREATE TABLE dbo.SupportTickets
(
  TicketId INT IDENTITY(1,1) PRIMARY KEY,
  Title NVARCHAR(200) NOT NULL,
  Description NVARCHAR(MAX) NOT NULL,
  Status NVARCHAR(30) NOT NULL,
  CreatedAt DATETIME NOT NULL,
  CreatedBy INT NOT NULL
);
END
GO

IF OBJECT_ID('dbo.AuditLog','U') IS NULL
BEGIN
CREATE TABLE dbo.AuditLog
(
  AuditLogId INT IDENTITY(1,1) PRIMARY KEY,
  EventSource NVARCHAR(150) NOT NULL,
  EventMessage NVARCHAR(1000) NOT NULL,
  LoggedAt DATETIME NOT NULL
);
END
GO

IF OBJECT_ID('dbo.OrdersView','V') IS NULL
BEGIN
EXEC('CREATE VIEW dbo.OrdersView AS
SELECT o.OrderId,o.CustomerId,o.Quantity,o.UnitPrice,o.Subtotal,o.TaxAmount,o.TotalAmount,o.Status,o.OrderDate,c.CustomerName
FROM dbo.Orders o INNER JOIN dbo.Customers c ON c.CustomerId=o.CustomerId');
END
GO

IF OBJECT_ID('dbo.ProductsView','V') IS NULL
BEGIN
EXEC('CREATE VIEW dbo.ProductsView AS SELECT * FROM dbo.Products');
END
GO

IF OBJECT_ID('dbo.InventoryView','V') IS NULL
BEGIN
EXEC('CREATE VIEW dbo.InventoryView AS
SELECT i.InventoryId,i.ProductId,p.ProductName,i.AvailableQuantity,i.ReservedQuantity,i.ReorderPoint
FROM dbo.Inventory i INNER JOIN dbo.Products p ON p.ProductId=i.ProductId');
END
GO

IF OBJECT_ID('dbo.InvoicesView','V') IS NULL
BEGIN
EXEC('CREATE VIEW dbo.InvoicesView AS
SELECT i.InvoiceId,i.InvoiceNumber,i.CustomerId,i.InvoiceDate,i.Amount,i.Status,c.CustomerName
FROM dbo.Invoices i INNER JOIN dbo.Customers c ON c.CustomerId=i.CustomerId');
END
GO

IF OBJECT_ID('dbo.OrderLinesView','V') IS NULL
BEGIN
EXEC('CREATE VIEW dbo.OrderLinesView AS
SELECT o.OrderId,p.ProductName,o.Quantity,o.UnitPrice
FROM dbo.Orders o CROSS JOIN dbo.Products p WHERE p.ProductId=o.CustomerId');
END
GO

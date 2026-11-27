USE DemoClassicAsp;
GO

IF NOT EXISTS (SELECT 1 FROM dbo.Users)
INSERT INTO dbo.Users(UserName,DisplayName,PasswordHash,RoleName,Status)
VALUES
('admin','Demo Administrator','DemoPass123','Administrator','A'),
('sales','Sales User','SalesPass123','Sales','A'),
('support','Support User','SupportPass123','Support','A');
GO

IF NOT EXISTS (SELECT 1 FROM dbo.Customers)
INSERT INTO dbo.Customers(CustomerName,Email,Phone,AddressLine1,City,PostalCode,Status)
VALUES
('Northwind Traders','orders@northwind.demo','555-1000','10 Harbor Way','Seattle','98101','A'),
('Fabrikam Ltd','billing@fabrikam.demo','555-2000','22 Market Road','Boston','02110','A'),
('Contoso LLC','accounting@contoso.demo','555-3000','33 Lake Avenue','Chicago','60601','A'),
('Adventure Works','sales@adventure.demo','555-4000','44 Trail Street','Denver','80202','A');
GO

IF NOT EXISTS (SELECT 1 FROM dbo.Products)
INSERT INTO dbo.Products(ProductName,Sku,Category,UnitPrice,Status)
VALUES
('USB Headset','ASP-229','Accessories',79.50,'A'),
('Printer Cable','ASP-104','Accessories',18.25,'A'),
('Shipping Labels','ASP-311','Office',42.00,'A'),
('Barcode Scanner','ASP-415','Electronics',225.00,'A');
GO

IF NOT EXISTS (SELECT 1 FROM dbo.Inventory)
INSERT INTO dbo.Inventory(ProductId,AvailableQuantity,ReservedQuantity,ReorderPoint)
SELECT p.ProductId,
CASE p.Sku WHEN 'ASP-104' THEN 5 WHEN 'ASP-229' THEN 18 WHEN 'ASP-311' THEN 2 ELSE 40 END,
CASE p.Sku WHEN 'ASP-229' THEN 12 ELSE 0 END,
10
FROM dbo.Products p;
GO

IF NOT EXISTS (SELECT 1 FROM dbo.Orders)
INSERT INTO dbo.Orders(CustomerId,Quantity,UnitPrice,Subtotal,TaxAmount,TotalAmount,Status,OrderDate)
SELECT TOP 4 c.CustomerId,
CASE c.CustomerId WHEN 1 THEN 10 ELSE 5 END,
CASE c.CustomerId WHEN 1 THEN 124.00 ELSE 86.50 END,
CASE c.CustomerId WHEN 1 THEN 1240.00 ELSE 432.50 END,
CASE c.CustomerId WHEN 1 THEN 99.20 ELSE 34.60 END,
CASE c.CustomerId WHEN 1 THEN 1339.20 ELSE 467.10 END,
CASE c.CustomerId WHEN 1 THEN 'Paid' WHEN 2 THEN 'Processing' ELSE 'Shipped' END,
DATEADD(DAY,-c.CustomerId,GETDATE())
FROM dbo.Customers c;
GO

IF NOT EXISTS (SELECT 1 FROM dbo.Invoices)
INSERT INTO dbo.Invoices(InvoiceNumber,CustomerId,InvoiceDate,Amount,Status)
SELECT 'INV-' + RIGHT('00000' + CAST(c.CustomerId AS NVARCHAR(5)),5),c.CustomerId,DATEADD(DAY,-c.CustomerId,GETDATE()),c.CustomerId*875.25,'Open'
FROM dbo.Customers c;
GO

IF NOT EXISTS (SELECT 1 FROM dbo.AuditLog)
INSERT INTO dbo.AuditLog(EventSource,EventMessage,LoggedAt)
VALUES
('Application','Demo database seeded','20260101'),
('Security','Test administrator account created','20260101'),
('Inventory','Initial inventory loaded','20260101');
GO

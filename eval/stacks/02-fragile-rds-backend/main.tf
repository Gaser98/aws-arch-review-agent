# Stack 02: Fragile RDS Backend (generic evaluation fixture)
resource "aws_vpc" "backend" {
  cidr_block = "10.1.0.0/16"
}

resource "aws_flow_log" "backend" {
  vpc_id       = aws_vpc.backend.id
  traffic_type = "ALL"
}

resource "aws_db_instance" "orders" {
  identifier              = "orders-db"
  engine                  = "postgres"
  engine_version          = "16.3"
  instance_class          = "db.t3.medium"
  allocated_storage       = 100
  username                = "dbadmin"
  password                = "changeme-not-a-real-secret"
  publicly_accessible     = true
  storage_encrypted       = false
  multi_az                = false
  backup_retention_period = 0
  deletion_protection     = false
  skip_final_snapshot     = true
}
